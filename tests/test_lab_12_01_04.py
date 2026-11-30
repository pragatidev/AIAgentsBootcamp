"""Lab 12.01.04 (24.10): replan_message and after_execute typed by the student; the replan cap deleted as the
break. The scripted planner always plans the order lookup, so DF-1010 is found and DF-9999 always misses."""

import re
import runpy
from pathlib import Path

import pytest
from langgraph.errors import GraphRecursionError

import config
from dataflow.patterns import plan_replan
from tests.fixtures.arch_r1 import LOOKUP_PLAN, ScriptedChat
from tests.fixtures.lg_r1 import lab_copy_dataflow

LAB = Path(__file__).resolve().parents[1] / "labs" / "12_01_04_plan_execute.py"
CAP = '    if misses_of(state.get("trace")) and state.get("replans", 0) < max_replans:\n'
T3005 = "You billed me twice for order DF-1010. Please reverse the extra charge."
DF9999 = T3005.replace("DF-1010", "DF-9999")


def _planner() -> ScriptedChat:
    return ScriptedChat(structured={"Plan": LOOKUP_PLAN})


@pytest.fixture
def scripted(monkeypatch):
    model = _planner()
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return model


def test_lab_found_stops_and_missing_replans_once(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model ScriptedChat None"
    assert out[1] == "langchain-core 1.6.2" and out[2] == "langgraph 1.2.11"
    stops = [line for line in out if line.startswith("replans ")]
    assert stops == [
        "replans 0 | stop done, every planned step ran",
        "replans 1 | stop stopped after 1 replan(s), lookup_order_by_id: unknown order",
    ]
    paths = [line.split(" | ")[0] for line in out if line.startswith("path ")]
    assert paths == ["path plan > execute > stop", "path plan > execute > replan > execute > stop"]
    assert "replan 1" in out
    assert "plant_unplanned_lookup" not in "\n".join(out)
    assert re.fullmatch(r"bill calls=3 tokens_in=300 tokens_out=30 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 3


def test_typed_pieces_match_the_package(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    hit = {"tool": "lookup_order_by_id", "result": {"found": True, "order_id": "DF-1010"}}
    miss = {"tool": "lookup_order_by_id", "result": {"found": False, "order_id": "DF-9999", "reason": "unknown order"}}
    blocked = {"tool": "lookup_order_by_id", "blocked": True, "reason": "not in plan"}
    for trace in ([hit], [miss], [blocked], [hit, blocked], []):
        for replans in (0, 1, 2):
            state = {"ticket": DF9999, "plan": LOOKUP_PLAN, "trace": trace, "replans": replans}
            assert lab["after_execute"](state) == plan_replan.after_execute(state)
            assert lab["replan_message"](state) == plan_replan.replan_message(state)
    mine = lab["build_plan_replan_desk"]
    mine.__globals__["chat"] = _planner()
    thread = {"configurable": {"thread_id": "same"}}
    for ticket in (T3005, DF9999):
        lab_out = mine().invoke({"ticket": ticket}, thread)
        package_out = plan_replan.build_plan_replan(model=_planner()).invoke({"ticket": ticket})
        for key in ("plan", "trace", "replans", "stop_reason"):
            assert lab_out.get(key) == package_out.get(key), key


def test_break_no_cap_replans_until_the_recursion_limit(scripted, tmp_path):
    broken = lab_copy_dataflow(LAB, tmp_path, CAP, '    if misses_of(state.get("trace")):\n')
    with pytest.raises(GraphRecursionError) as caught:
        runpy.run_path(str(broken), run_name="__main__")
    assert str(caught.value).splitlines()[0] == (
        "Recursion limit of 10 reached without hitting a stop condition. "
        "You can increase the limit by setting the `recursion_limit` config key."
    )
    assert scripted.calls == 1 + 5  # T-3005's plan, then DF-9999's plan and four replans in ten steps
