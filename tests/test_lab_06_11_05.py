"""Lab 06.11.05 (26.4): check_sources typed by the student; the knowledge base's file list in place of the files read
as the break. The research_agent folder is moved to tmp_path, so the report is never written into the repo. A scripted
model reads wiki/shipping.md and writes a report that cites it (tests/fixtures/arch_r3.py)."""

import re
import runpy
from pathlib import Path

import pytest

import config
from research_agent import agent as agent_mod
from research_agent import check
from tests.fixtures.arch_r3 import (
    REPORT,
    SHIPPING_REPORT,
    UNREAD_REPORT,
    UNREAD_REPORT_READS,
    research_model,
    shipping_model,
)
from tests.fixtures.lab_copy import lab_copy

LAB = Path(__file__).resolve().parents[1] / "labs" / "06_11_05_portfolio_research_agent.py"
READ_LINE = "    read = {clean(path) for path in read_paths}\n"
UNREAD = "knowledge_base/customer_facing/terms_of_service.markdown"


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    folder = tmp_path / "research_agent"
    monkeypatch.setattr(agent_mod, "PACKAGE_DIR", folder)
    model = shipping_model()
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return folder, model


def test_the_command_writes_a_report_the_sensor_passes_and_the_fixture_fails(scripted, capsys):
    folder, model = scripted
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None" and out[3] == "deepagents 0.7.13"
    assert out[4] == "knowledge base files 22"
    assert "files this run wrote ['reports/shipping_delays.md']" in out
    assert "report reports/shipping_delays.md" in out
    assert (folder / "reports" / "shipping_delays.md").read_text(encoding="utf-8") == SHIPPING_REPORT
    assert "read by the agent ['wiki/shipping.md']" in out
    assert "cited in Sources ['wiki/shipping.md']" in out
    verdicts = [line for line in out if line.startswith("sensor ")]
    assert verdicts == ["sensor PASS | every cited file was read", "sensor FAIL | cited but never read: " + UNREAD]
    assert re.fullmatch(r"bill calls=3 tokens_in=300 tokens_out=30 seconds=\d+\.\d", out[-1])
    assert model.calls == 3


CASES = [
    (SHIPPING_REPORT, ["wiki/shipping.md"]),
    (SHIPPING_REPORT, ["shipping.md"]),
    (SHIPPING_REPORT, ["/dataflow/wiki/shipping.md"]),
    (SHIPPING_REPORT, []),
    (UNREAD_REPORT, UNREAD_REPORT_READS),
    (UNREAD_REPORT, UNREAD_REPORT_READS + ["legal_compliance/terms_of_service.markdown"]),
    (UNREAD_REPORT, UNREAD_REPORT_READS + ["customer_facing/terms_of_service.markdown"]),
    (REPORT, ["wiki/return_policy.md"]),
    ("**Sources**:\n- `wiki/shipping.md` (shipping times)\n", ["wiki/shipping.md"]),
    ("# A report\n\nNo list of sources at all.\n", ["wiki/shipping.md"]),
    ("## Sources\n- the policy team\n\n## Next\n- wiki/shipping.md\n", ["wiki/shipping.md"]),
]


def test_typed_check_sources_matches_the_package(scripted, capsys):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    capsys.readouterr()
    for text, reads in CASES:
        assert lab["check_sources"](text, reads) == check.check_sources(text, reads), (text, reads)
    assert check.check_sources(UNREAD_REPORT, UNREAD_REPORT_READS)["unread"] == [UNREAD]
    assert check.check_sources("# A report\n", [])["why"] == "the report has no Sources section"


def test_readlog_sees_the_readers_reads_inside_task(tmp_path):
    reads = check.ReadLog()
    agent = agent_mod.build_research_agent(model=research_model())
    state = agent.invoke({"messages": [{"role": "user", "content": "returns"}]}, {"callbacks": [reads]})
    assert [m.name for m in state["messages"] if m.type == "tool"].count("read_document") == 0  # the lead never read
    assert reads.paths == ["wiki/return_policy.md"]  # the reader did, inside task
    assert check.check_sources(REPORT, reads.paths)["ok"] is True


def test_break_the_file_list_passes_the_unread_source(scripted, tmp_path, capsys):
    broken = lab_copy(LAB, tmp_path, READ_LINE, "    read = {clean(path) for path in document_names()}\n")
    runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    verdicts = [line for line in out if line.startswith("sensor ")]
    assert verdicts == ["sensor PASS | every cited file was read"] * 2
