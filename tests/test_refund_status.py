"""The capstone's reference change (36.2): "Where is my refund?" reads the ledger and never parks. No live model."""

from __future__ import annotations

import pytest

from dataflow.serve import app as serve
from dataflow.tools import refund as refund_mod
from dataflow.tools.refund_status import asks_refund_status, refund_status, status_sentence


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = tmp_path / "refunds.jsonl"
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(path))
    monkeypatch.setattr(refund_mod, "REFUNDS_PATH", path)
    return path


def test_a_status_question_is_not_a_new_refund():
    assert asks_refund_status("Where is my refund for order DF-1001?")
    assert asks_refund_status("what's the refund status on df-1005")
    assert not asks_refund_status("Please refund order DF-1001. The desk lamp is unused.")
    assert not asks_refund_status("Where is my refund?"), "no order named: nothing to read"


def test_the_tool_reads_the_ledger_and_writes_nothing(ledger):
    assert refund_status.invoke({"order_id": "DF-1001"}).startswith("No refund is on file for order DF-1001.")
    refund_mod.write_refund("DF-1001", 49.0, "reviewer approved", actor="reviewer-1")
    before = ledger.read_text(encoding="utf-8")
    assert refund_status.invoke({"order_id": "df-1001"}) == (
        "A refund of 49.0 for order DF-1001 is on file, approved by reviewer-1.")
    assert ledger.read_text(encoding="utf-8") == before
    assert status_sentence("DF-1002", rows=[]).startswith("No refund is on file for order DF-1002.")


def test_the_door_answers_a_status_question_from_the_ledger_and_never_parks(ledger, monkeypatch):
    for name in ("DATAFLOW_UI_MODEL", "DATAFLOW_API_KEYS", "DATAFLOW_NO_REFUND_STATUS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(serve, "_real_run", lambda *a, **k: pytest.fail("a status question reached a graph"))
    body = serve.run_ticket("Where is my refund for order DF-1001?", None, "anon")
    assert body["route"] == "refund_status" and body["parked"] is False
    assert body["reply"].startswith("No refund is on file for order DF-1001.")
    assert refund_mod.read_refunds() == []


def test_with_the_break_flag_the_status_question_goes_to_the_refund_graph(ledger, monkeypatch):
    monkeypatch.delenv("DATAFLOW_UI_MODEL", raising=False)
    monkeypatch.setenv("DATAFLOW_NO_REFUND_STATUS", "1")
    seen = []
    monkeypatch.setattr(serve, "_real_run", lambda ticket, *a, **k: seen.append(ticket) or {
        "thread_id": "t", "route": "refund", "reply": "Waiting for a reviewer to confirm the refund.", "parked": True})
    body = serve.run_ticket("Where is my refund for order DF-1001?", None, "anon")
    assert seen and body["parked"] is True


def test_the_golden_row_asks_the_new_question_and_scores_it(monkeypatch):
    from eval.runners.golden import load_golden, run_status, score_golden_row

    row = next(r for r in load_golden() if r["kind"] == "status")
    monkeypatch.delenv("DATAFLOW_NO_REFUND_STATUS", raising=False)
    assert score_golden_row(row, run_status(row))["context_recall"] == 1
    monkeypatch.setenv("DATAFLOW_NO_REFUND_STATUS", "1")
    assert score_golden_row(row, run_status(row))["context_recall"] == 0


def test_the_fixture_door_answers_the_status_question_too(ledger, monkeypatch):
    # the smoke's offline test runs the door on its fixture model; the status read needs no model
    monkeypatch.setenv("DATAFLOW_UI_MODEL", "fixture")
    body = serve.run_ticket("Where is my refund for order DF-1001?", None, "anon")
    assert body["route"] == "refund_status" and body["parked"] is False
