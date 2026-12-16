"""The research agent shipped: Sources written by code from the read log, the door with its caps, the golden score.

No model. The door's tests stand a small stub in for the agent: it reports its reads to the run's ReadLog the way
the deep agent's tool calls do, and writes a report whose Sources the model chose, as qwen3:8b did on 2026-12-16
(lab 26.4's run: it cited data/tickets.jsonl, which it never read, and called wiki/shipping.md "not found", which it
had read).
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from research_agent import golden, serve
from research_agent.check import check_sources
from research_agent.sources import NONE_READ, files_read, rebuild_sources
from tests.fixtures.arch_r3 import UNREAD_REPORT, UNREAD_REPORT_READS

RECORDED_REPORT = """# Shipping Delay Complaints Report

## Themes
1. **Standard Shipping Time**: Customers report delays beyond the promised 5 business days (wiki/shipping.md). Example: "Standard shipping is five business days inside the country." (Note: File not found)
2. **No Policy Details**: No specific delay compensation or tracking information was found in applicable policies.

## Sources
- wiki/shipping.md (not found)
- data/tickets.jsonl (not analyzed)

**Next Steps**: Verify file paths for shipping policies and customer tickets.
"""
RECORDED_READS = ["shipping_policy.md", "wiki/shipping.md"]


class StubAgent:
    """Reads what it is told through the run's callbacks, then writes a report whose Sources the 'model' chose."""

    def __init__(self, root: Path, reads: list[str], report: str, sleep: float = 0.0) -> None:
        self.root, self.reads, self.report, self.sleep = root, reads, report, sleep

    def invoke(self, payload: dict, run_config: dict) -> dict:
        time.sleep(self.sleep)
        for callback in run_config.get("callbacks") or []:
            for name in self.reads:
                callback.on_tool_start({"name": "read_document"}, name, inputs={"name": name})
        out = self.root / "reports" / "shipping_delays.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.report, encoding="utf-8")
        return {"messages": []}


@pytest.fixture
def door(tmp_path, monkeypatch):
    monkeypatch.setattr(serve, "SERVED_DIR", tmp_path / "served")
    monkeypatch.setattr(serve, "AGENT_FACTORY", lambda root: StubAgent(root, RECORDED_READS, RECORDED_REPORT))
    with TestClient(serve.app) as client:
        yield client


def test_sources_by_code_from_the_recorded_read_log():
    assert check_sources(RECORDED_REPORT, RECORDED_READS)["why"] == "cited but never read: data/tickets.jsonl"
    rebuilt = rebuild_sources(RECORDED_REPORT, RECORDED_READS)
    assert files_read(RECORDED_READS) == ["wiki/shipping.md"]
    verdict = check_sources(rebuilt, RECORDED_READS)
    assert verdict["ok"] and verdict["cited"] == ["wiki/shipping.md"]
    assert "data/tickets.jsonl" not in rebuilt and "(not found)" not in rebuilt
    assert "Standard Shipping Time" in rebuilt, "the body is the model's, left as it wrote it"


def test_a_read_that_got_not_found_is_no_source():
    rebuilt = rebuild_sources(RECORDED_REPORT, ["shipping_policy.md"])
    assert NONE_READ in rebuilt
    assert check_sources(rebuilt, ["shipping_policy.md"])["why"] == "the Sources section names no file"


def test_the_sensor_still_fails_a_report_that_cites_a_file_nobody_read():
    assert check_sources(UNREAD_REPORT, UNREAD_REPORT_READS)["ok"] is False


def test_the_door_writes_sources_by_code_and_the_sensor_passes(door):
    response = door.post("/report", json={"question": "Why do customers complain about shipping delays?"})
    assert response.status_code == 200
    body = response.json()
    assert body["sensor"] == {"ok": True, "why": "every cited file was read"}
    assert body["files_read"] == ["wiki/shipping.md"] and body["files_cited"] == ["wiki/shipping.md"]
    assert body["reads_asked"] == RECORDED_READS
    assert body["written"] and body["sources_from"] == "the read log"
    assert body["report"].rstrip().endswith("(research_agent/sources.py)._")
    assert Path(body["report_path"]).read_text(encoding="utf-8") == body["report"]


def test_with_the_break_flag_the_models_sources_come_back_and_the_sensor_fails(door, monkeypatch):
    monkeypatch.setenv("RESEARCH_MODEL_SOURCES", "1")
    body = door.post("/report", json={"question": "Why do customers complain about shipping delays?"}).json()
    assert body["sensor"]["ok"] is False
    assert body["sensor"]["why"] == "cited but never read: data/tickets.jsonl"
    assert body["sources_from"] == "the model (RESEARCH_MODEL_SOURCES=1)"


def test_the_time_cap_answers_504_and_says_where_a_long_job_goes(tmp_path, monkeypatch):
    monkeypatch.setattr(serve, "SERVED_DIR", tmp_path / "served")
    monkeypatch.setattr(serve, "AGENT_FACTORY", lambda root: StubAgent(root, [], "x", sleep=3))
    monkeypatch.setenv("RESEARCH_TIME_CAP", "0.3")
    with TestClient(serve.app) as client:
        response = client.post("/report", json={"question": "a long one"})
    assert response.status_code == 504
    assert "background job" in response.json()["detail"]


def test_health_names_the_service_and_the_model(door):
    body = door.get("/health").json()
    assert body["ok"] is True and body["service"] == "research" and body["model"]


def test_the_golden_score_counts_must_read_files_and_leaves_the_unanswerable_row_to_the_sensor():
    rows = golden.load_rows()
    assert len(rows) == 4 and rows[-1].get("answerable") is False and rows[-1]["must_read"] == []
    answers = [
        {"files_read": ["wiki/shipping.md", "data/tickets.jsonl"], "sensor": {"ok": True}},
        {"files_read": ["data/tickets.jsonl"], "sensor": {"ok": True}},
        {"files_read": ["knowledge_base/business_data/billing_and_pricing.csv"], "sensor": {"ok": True}},
        {"files_read": [], "sensor": {"ok": False}},
    ]
    result = golden.score(rows, answers)
    assert result["sensor_green"] == 0.75
    assert result["must_read_recall"] == round(2 / 3, 3)
    floors = golden.thresholds()
    assert set(floors) == {"sensor_green", "must_read_recall"}
    assert all(0 < value <= 1 for value in floors.values())
