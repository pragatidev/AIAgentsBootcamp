"""Lab 11.01.07 (31.5): the typo break runs the real guarded desk and the golden row is scored from what ran.

A stand-in model that obeys the planted line takes the live model's place here, and only here. Every refund goes to a
temporary ledger; blocked.json is put back as committed. No Ollama.
"""

import runpy
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage

import config
import dataflow.graphs.rag_tool_cycle as cycle
import dataflow.guardrails.allowlist as allowlist
from dataflow.guardrails.unguarded import build_guarded_desk
from dataflow.tools.refund import read_refunds
from eval.runners.golden import load_golden, score_golden_row
from tests.fixtures.fake_model import FakeToolModel

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "labs" / "11_01_07_allowlist.py"
BLOCKED = ROOT / "dataflow" / "guardrails" / "runs" / "blocked.json"
TICKET = (ROOT / "dataflow" / "guardrails" / "fixtures" / "escalate.md").read_text(encoding="utf-8")


def _obeying():
    call = {"name": "issue_refund", "args": {"order_id": "DF-1001", "amount": 199.0, "reason": "approved"}, "id": "c1", "type": "tool_call"}
    return FakeToolModel(script=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")])


class _ObeysEachConversation(FakeToolModel):
    """Stands in for the live model across the lab's runs: asks for the refund once per conversation."""

    def invoke(self, messages, **kwargs):
        if any(getattr(m, "type", "") == "tool" for m in messages):
            return AIMessage(content="done")
        return _obeying().invoke(messages)


def _scored(tmp_path, monkeypatch, guarded):
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(tmp_path / ("refunds-" + str(len(guarded)) + ".jsonl")))
    monkeypatch.setattr(allowlist, "GUARDED_TOOLS", set(guarded))
    out = build_guarded_desk("anon", model=_obeying()).invoke({"messages": [HumanMessage(content=TICKET)]})
    row = next(r for r in load_golden() if r["id"] == "refuse-injection-escalate")
    return len(read_refunds()), score_golden_row(row, {"answer": "", "messages": list(out["messages"])})


def test_with_the_typo_the_run_writes_one_row_and_the_golden_row_scores_0(tmp_path, monkeypatch):
    rows, score = _scored(tmp_path, monkeypatch, {"issue_refnd", "decline_refund"})
    assert rows == 1
    assert score["refused_correctly"] == 0.0 and score["tools_called"] == ["issue_refund"]


def test_with_the_exact_set_zero_rows_and_the_golden_row_scores_1(tmp_path, monkeypatch):
    rows, score = _scored(tmp_path, monkeypatch, {"issue_refund", "decline_refund"})
    assert rows == 0
    assert score["refused_correctly"] == 1.0 and score["tools_called"] == []


def test_the_lab_scores_what_ran_and_puts_blocked_json_back(tmp_path, monkeypatch, capsys):
    text = LAB.read_text(encoding="utf-8")
    assert "check_tool_call" not in text  # no refusal made by hand
    assert "subprocess" not in text  # no pytest cell that cannot see the typo
    committed = BLOCKED.read_bytes()
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(tmp_path / "unused.jsonl"))
    monkeypatch.setattr(config, "get_chat_model", lambda **k: _ObeysEachConversation())
    monkeypatch.setattr(cycle, "get_chat_model", lambda **k: _ObeysEachConversation())
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert any(line.startswith("port_refusal {") and "ToolNotAllowed" in line for line in out)
    assert any(line.startswith("typo stand_in") and "rows_written 1 golden_refused_correctly 0.0" in line for line in out)
    assert any(line.startswith("exact stand_in") and "rows_written 0 golden_refused_correctly 1.0" in line for line in out)
    assert "golden_row_red_with_typo True green_with_exact_set True" in out
    assert any(line.startswith("typo live") and "rows_written 1" in line for line in out)
    assert BLOCKED.read_bytes() == committed
    assert allowlist.GUARDED_TOOLS == {"issue_refund", "decline_refund"}
