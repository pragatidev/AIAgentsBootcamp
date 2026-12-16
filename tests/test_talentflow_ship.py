"""TalentFlow shipped: the summary check, the top line from code, the door, the golden score. No model.

RECORDED_ROWS and RECORDED_SUMMARY are qwen3:8b's run over all ten resumes on 2026-12-16 (the capstones design's
probe): three candidates scored 95, and the summary named two of them.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from talentflow import golden, serve
from talentflow.check import check_summary, pile_names
from talentflow.graphs import score_resumes
from talentflow.graphs.score_resumes import ResumeScore
from talentflow.summary import top_line

RECORDED = [
    ("Alex Thompson", 95, "strong"), ("Emily Watson", 95, "strong"), ("Sarah Chen", 95, "strong"),
    ("Lisa Park", 88, "possible"), ("Mike Rodriguez", 75, "possible"), ("David Kim", 70, "possible"),
    ("Maria Garcia", 65, "possible"), ("John Smith", 30, "no"), ("Jennifer Wilson", 25, "no"),
    ("Robert Johnson", 10, "no"),
]
RECORDED_ROWS = [{"name": n, "score": s, "fit": f, "reason": "recorded"} for n, s, f in RECORDED]
RECORDED_SUMMARY = (
    "Alex Thompson and Emily Watson are the top two candidates with scores of 95. Lisa Park follows with a score of 88. "
    "The remaining candidates have scores ranging from 75 to 10, with varying fit levels."
)


class ScriptedChat:
    """Scores each resume from RECORDED by the candidate's name, and answers every plain call with the words given."""

    def __init__(self, words: str = RECORDED_SUMMARY) -> None:
        self.words = words

    def with_structured_output(self, schema):
        assert schema is ResumeScore
        return self

    def invoke(self, messages):
        user = messages[-1]["content"]
        found = re.match(r"Candidate: (.+)\n", user)
        if found:
            name = found.group(1)
            _, s, f = next(r for r in RECORDED if r[0] == name)
            return ResumeScore(score=s, fit=f, reason="scripted")
        return AIMessage(content=self.words)


@pytest.fixture
def scripted(monkeypatch):
    monkeypatch.setattr(score_resumes, "get_chat_model", lambda *a, **k: ScriptedChat())


def test_the_check_goes_red_on_the_recorded_summary_and_table():
    verdict = check_summary(RECORDED_SUMMARY, RECORDED_ROWS)
    assert verdict["ok"] is False
    assert verdict["top_missing"] == ["Sarah Chen"]
    assert verdict["why"] == "leaves out a candidate at the top score 95: Sarah Chen"


def test_the_check_fails_a_name_not_in_the_table_and_a_number_it_does_not_hold():
    rows = RECORDED_ROWS[:9]  # Robert Johnson not scored
    said = top_line(rows) + " Robert Johnson trails at 12."
    verdict = check_summary(said, rows)
    assert verdict["named_not_in_table"] == ["Robert Johnson"] and verdict["numbers_not_in_table"] == [12]


def test_summary_top_line_by_code_passes_the_check_on_the_same_model_words(scripted):
    out = serve.screen()
    assert [r["name"] for r in out["table"]][:3] == ["Alex Thompson", "Emily Watson", "Sarah Chen"]
    assert out["summary"].startswith("Top score 95: Alex Thompson, Emily Watson and Sarah Chen. ")
    assert RECORDED_SUMMARY in out["summary"], "the model's words follow the line from code"
    assert out["check"]["ok"] is True, out["check"]["why"]


def test_with_the_break_flag_the_models_own_summary_comes_back_and_the_check_fails(scripted, monkeypatch):
    monkeypatch.setenv("TALENTFLOW_MODEL_SUMMARY", "1")
    out = serve.screen()
    assert out["summary"] == RECORDED_SUMMARY
    assert out["check"]["ok"] is False and out["check"]["top_missing"] == ["Sarah Chen"]
    assert out["summary_from"] == "the model alone (TALENTFLOW_MODEL_SUMMARY=1)"


def test_the_door_screens_the_pile_and_a_posted_pile(scripted):
    with TestClient(serve.app) as client:
        assert client.get("/health").json()["service"] == "talentflow"
        body = client.post("/screen", json={}).json()
        assert body["resumes_in"] == 10 and len(body["table"]) == 10 and body["check"]["ok"]
        two = [{"name": "Robert Johnson", "text": "Marketing manager."}, {"name": "John Smith", "text": "HTML, CSS."}]
        small = client.post("/screen", json={"job": "Full stack engineer.", "resumes": two}).json()
        assert [r["name"] for r in small["table"]] == ["John Smith", "Robert Johnson"]
        assert small["summary"].startswith("Top score 30: John Smith.")
        assert small["check"]["ok"] is False and "Alex Thompson" in small["check"]["named_not_in_table"]
        assert client.post("/screen", json={"resumes": [{"name": "", "text": "x"}]}).status_code == 422


def test_the_golden_bands_hold_on_the_recorded_run_and_an_invariant_breaks_on_a_twice_scored_name():
    rows = golden.load_rows()
    assert {r["name"] for r in rows if r["kind"] == "anchor"} <= set(pile_names())
    assert all(r["rule"] for r in rows)
    answer = {"resumes_in": 10, "table": RECORDED_ROWS, "check": {"ok": True}}
    assert golden.score_run(rows, answer)["anchors_in_band"] == 1.0
    assert golden.score_run(rows, answer)["invariants"] == 1.0
    twice = dict(answer, table=RECORDED_ROWS[:9] + [RECORDED_ROWS[0]])
    assert golden.score_run(rows, twice)["invariants"] == 0.0
    assert set(golden.thresholds()) == {"anchors_in_band", "invariants"}
