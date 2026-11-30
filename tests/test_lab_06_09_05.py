"""Lab 06.09.05 (25.8): transfer_to_billing, by_active_agent and the refund guard typed by the student; the guard
line deleted as the break. One scripted model plays triage and billing by their prompts (tests/fixtures/arch_r2.py);
the stand-in triage asks for the refund tool first. Every call is 100 tokens in and 10 out."""

import re
import runpy
from pathlib import Path

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.types import Command

import config
from dataflow.graphs import v7_handoffs as handoffs
from dataflow.tools import refund as refund_mod
from tests.fixtures.arch_r2 import T3005, RoleChat, handoff_script, impatient_triage
from tests.fixtures.lab_copy import lab_copy

LAB = Path(__file__).resolve().parents[1] / "labs" / "06_09_05_handoffs_with_command.py"
GUARD = '    if runtime.state.get("active_agent") != "billing": return REFUND_REFUSED  # the guard\n'
ASK = {"messages": [{"role": "user", "content": T3005}]}


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(tmp_path / "refunds.jsonl"))
    model = RoleChat(by_role=handoff_script)
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return model


def _stand_in(out: list[str]) -> list[str]:
    return out[next(i for i, line in enumerate(out) if line.startswith("stand-in:")) :]


def test_t3005_hands_off_parks_and_the_stand_in_is_refused(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None"
    assert out[1] == "langchain-core 1.6.2" and out[2] == "langgraph 1.2.11"
    assert "path model > tools > model > tools > model" in out
    assert "parked, payload {'action': 'refund', 'order_id': 'DF-1010', 'amount': 22.0, 'question': 'Approve this refund of 22.0 on order DF-1010?'}" in out
    history = [line for line in out if line.startswith("  step ")]
    agents = [line.split("| active_agent ")[1].split(" |")[0] for line in history]
    assert agents.index("billing") > 0 and set(agents[: agents.index("billing")]) == {"triage (no value yet)"}
    assert any("ai asks transfer_to_billing" in line for line in history)
    assert "  step 5 | active_agent billing | next ('tools',) | ai asks propose_refund {\"order_id\": \"DF-1010\", \"amount\": 22.0}" in history
    assert "resumed with approve, path tools > model" in out
    assert "refund rows 1" in out
    stand_in = _stand_in(out)
    assert "  tool propose_refund: Refused: only the billing agent may propose a refund. Transfer the conversation to billing" in stand_in
    assert "  parked no" in stand_in and "  refund rows 1" in stand_in
    assert "  active_agent triage (no value yet)" in stand_in
    assert re.fullmatch(r"bill calls=4 tokens_in=400 tokens_out=40 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 4


def test_typed_tools_and_middleware_match_the_package(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    for name in ("transfer_to_billing", "propose_refund"):
        assert convert_to_openai_tool(lab[name]) == convert_to_openai_tool(getattr(handoffs, name)), name
    runs = []
    for desk in (lab["build_desk"](RoleChat(by_role=handoff_script)), handoffs.build_handoff_desk(RoleChat(by_role=handoff_script))):
        thread = {"configurable": {"thread_id": "same"}}
        desk.invoke(ASK, thread)
        parked = desk.get_state(thread)
        done = desk.invoke(Command(resume="approve"), thread)
        runs.append((
            [(m.type, getattr(m, "name", None), str(m.content)[:40]) for m in done["messages"]],
            parked.interrupts[0].value,
            done["active_agent"],
        ))
    assert runs[0] == runs[1]
    assert runs[0][2] == "billing"
    assert len(refund_mod.read_refunds()) == 3  # the lab's own run, then one row from each desk here


def test_hidden_tool_runs_and_only_the_guard_refuses(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    for desk in (lab["build_desk"](impatient_triage()), handoffs.build_handoff_desk(impatient_triage())):
        out = desk.invoke(ASK, {"configurable": {"thread_id": "t"}})
        refused = [m for m in out["messages"] if m.type == "tool"]
        assert [(m.name, m.content) for m in refused] == [("propose_refund", handoffs.REFUND_REFUSED)]
        assert "__interrupt__" not in out and "active_agent" not in out


def test_break_parks_a_refund_before_billing_looked(scripted, tmp_path, capsys):
    broken = lab_copy(LAB, tmp_path, GUARD, "")
    data = tmp_path / "dataflow" / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "tickets.jsonl").write_text((Path(__file__).resolve().parents[1] / "dataflow" / "data" / "tickets.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert "refund rows 1" in out  # T-3005 runs as before
    stand_in = _stand_in(out)
    assert "  parked, payload {'action': 'refund', 'order_id': 'DF-1010', 'amount': 22.0, 'question': 'Approve this refund of 22.0 on order DF-1010?'}" in stand_in
    assert "  active_agent triage (no value yet)" in stand_in
    assert not any("Refused" in line for line in stand_in)
