"""Lab 06.09.03 (25.6): check_finding and its two lines in the lead typed by the student; the call deleted as the
break. The scripted lead picks billing until a billing note is in the notes, then the writer; the stand-in
specialist (tests/fixtures/arch_r2.py) returns a finding for DF-9999. Every call is 100 tokens in and 10 out."""

import re
import runpy
from pathlib import Path

import pytest

import config
from dataflow.graphs import v7_supervisor as v7
from tests.fixtures.arch_r1 import text_of
from tests.fixtures.arch_r2 import FINDING_1010, REPLY_1010, T3005, RoleChat
from tests.fixtures.lg_r1 import lab_copy_dataflow

LAB = Path(__file__).resolve().parents[1] / "labs" / "06_09_03_debug_a_failed_handoff.py"
CHECK = "    rejected = check_finding(notes, ticket)\n"
REJECTED = "{'source': 'supervise', 'rejected': True, 'reason': 'finding names DF-9999 which is not in the ticket'}"


def billing_then_writer(messages) -> dict:
    if "'source': 'billing'" in text_of(messages):
        return {"step": "writer", "why": "the billing finding is enough to reply"}
    return {"step": "billing", "why": "the ticket says billed twice"}


def team_model() -> RoleChat:
    return RoleChat(replies=[REPLY_1010], structured={"NextStep": billing_then_writer, "BillingFinding": FINDING_1010})


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(tmp_path / "refunds.jsonl"))
    model = team_model()
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return model


def _runs(out: list[str]) -> tuple[list[str], list[str]]:
    split = next(i for i, line in enumerate(out) if line.startswith("run 2:"))
    return out[:split], out[split:]


def test_real_specialist_parks_and_the_stand_in_is_escalated(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None"
    assert out[1] == "langchain-core 1.6.2" and out[2] == "langgraph 1.2.11"
    real, stand_in = _runs(out)
    assert any("payload {'action': 'refund', 'order_id': 'DF-1010', 'amount': 22.0" in line for line in real)
    assert "path supervise > billing > supervise > writer | next ()" in real
    assert "refund rows 1" in real
    assert "note {'source': 'billing', 'order_id': 'DF-9999', 'amount': 22.0, 'refund_eligible': True, 'reason': 'stand-in: read the wrong order'}" in stand_in
    assert "note " + REJECTED in stand_in
    assert "path supervise > billing > supervise > escalate | next ()" in stand_in
    assert "reply Escalated to a person: finding names DF-9999 which is not in the ticket" in stand_in
    assert not any("parked" in line for line in stand_in)
    assert "refund rows 1" in stand_in  # no new row
    assert re.fullmatch(r"bill calls=6 tokens_in=600 tokens_out=60 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 6  # run 1: two lead calls, the finding, the reply; run 2: two lead calls


FINDING_9999 = {"source": "billing", "order_id": "DF-9999", "amount": 22.0, "refund_eligible": True, "reason": "x"}
# (notes, whether the latest finding names an order that is not in the ticket)
NOTE_SETS = [
    ([], False),
    ([{"source": "billing", **FINDING_1010}], False),
    ([FINDING_9999], True),
    ([{"source": "policy", "path": "wiki/return_policy.md", "paragraph": "30 days"}, FINDING_9999], True),
    ([FINDING_9999, {"source": "supervise", "rejected": True, "reason": "earlier"}], True),
    ([FINDING_9999, {"source": "billing", **FINDING_1010}], False),
]


@pytest.mark.parametrize("notes,bad", NOTE_SETS)
@pytest.mark.parametrize("handoffs", [0, 4])
def test_typed_check_and_lead_step_match_the_package(scripted, notes, bad, handoffs):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    state = {"ticket": T3005, "notes": notes, "handoffs": handoffs}
    decision = v7.NextStep(step="writer", why="enough to reply")
    mine = lab["lead_step"](decision, state)
    package = v7.run_supervise(state, model=RoleChat(structured={"NextStep": decision.model_dump()}))
    assert mine.goto == package.goto
    for key in ("next_step", "handoffs", "notes", "stop_reason"):
        assert mine.update.get(key) == package.update.get(key), key
    assert (lab["check_finding"](notes, T3005) is not None) == bad
    assert (package.goto == "escalate") == bad


def test_break_parks_a_refund_on_the_order_the_customer_never_named(scripted, tmp_path, capsys):
    broken = lab_copy_dataflow(LAB, tmp_path, CHECK, "    rejected = None\n")
    runpy.run_path(str(broken), run_name="__main__")
    _, stand_in = _runs(capsys.readouterr().out.splitlines())
    assert any(
        line.startswith("parked at the writer, payload {'action': 'refund', 'order_id': 'DF-9999', 'amount': 22.0")
        and "'question': 'Approve this refund of 22.0 on order DF-9999?'" in line
        for line in stand_in
    )
    assert not any(REJECTED in line for line in stand_in)
    assert "path supervise > billing > supervise | next ('writer',)" in stand_in
    assert "refund rows 1" in stand_in  # parked, nothing written yet: the person at the gate is the only check
