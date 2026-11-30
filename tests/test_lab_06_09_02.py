"""Lab 06.09.02 (25.5): route and the lead's add_node line typed by the student; the handoff count dropped as the
break. The scripted lead picks billing, then the writer; every call is 100 tokens in and 10 out."""

import re
import runpy
from pathlib import Path

import pytest
from langgraph.errors import GraphRecursionError
from langgraph.types import Command

import config
from dataflow.graphs import v7_supervisor as v7
from dataflow.tools import refund as refund_mod
from tests.fixtures.arch_r2 import FINDING_1010, LEAD_BILLING_THEN_WRITER, REPLY_1010, T3005, RoleChat, never_settles
from tests.fixtures.lg_r1 import lab_copy_dataflow

LAB = Path(__file__).resolve().parents[1] / "labs" / "06_09_02_build_a_supervisor.py"
HANDOFF = '    update = {"next_step": step, "handoffs": n + 1}\n'


def team_model(lead=None) -> RoleChat:
    return RoleChat(
        replies=[REPLY_1010],
        structured={"NextStep": lead or list(LEAD_BILLING_THEN_WRITER), "BillingFinding": FINDING_1010},
    )


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(tmp_path / "refunds.jsonl"))
    model = team_model()
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return model


def test_lab_parks_t3005_resumes_once_and_caps_the_stand_in(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None"
    assert out[1] == "langchain-core 1.6.2" and out[2] == "langgraph 1.2.11"
    assert "path supervise > billing > supervise" in out
    assert "handoffs 2 | next ('writer',)" in out
    assert any(line.startswith("parked at the writer, payload {'action': 'refund', 'order_id': 'DF-1010', 'amount': 22.0") for line in out)
    assert "resumed with approve, path writer" in out
    assert "refund rows 1" in out
    assert "usage_tokens 440 (the team's own count: tokens in plus out, added by add_usage)" in out
    hops = [line for line in out if line.startswith("  supervise -> handoff")]
    assert hops == [
        "  supervise -> handoff 1 next billing",
        "  supervise -> handoff 2 next policy",
        "  supervise -> handoff 3 next billing",
        "  supervise -> handoff 4 next policy",
        "  supervise -> handoff 5 next writer",
    ]
    assert "stop_reason handoff cap 4 reached | handoffs 5 | next ('writer',)" in out
    assert re.fullmatch(r"bill calls=4 tokens_in=400 tokens_out=40 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 4


def _routes(graph, thread_id: str) -> dict:
    thread = {"configurable": {"thread_id": thread_id}}
    graph.invoke({"ticket": T3005}, thread)
    parked = graph.get_state(thread)
    done = graph.invoke(Command(resume="approve"), thread)
    keep = ("notes", "next_step", "handoffs", "usage_tokens", "refund", "reply")
    return {"payload": parked.interrupts[0].value, "next": parked.next, **{k: done.get(k) for k in keep}}


def test_student_graph_routes_t3005_like_the_package(scripted, tmp_path, monkeypatch):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    mine_model, package_model = team_model(), team_model()
    mine = _routes(lab["build_team"](lab["make_lead"](mine_model), mine_model), "mine")
    package = _routes(v7.build_v7_supervisor(model=package_model), "package")
    assert mine == package
    assert mine["handoffs"] == 2 and mine["refund"]["order_id"] == "DF-1010"
    assert mine_model.calls == package_model.calls == 4


@pytest.mark.parametrize("step", ["billing", "policy", "writer", "escalate"])
@pytest.mark.parametrize("handoffs", [0, 3, 4, 5])
@pytest.mark.parametrize("cap", [4, None])
def test_typed_route_matches_the_package(scripted, step, handoffs, cap):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    state = {"ticket": T3005, "notes": [], "handoffs": handoffs}
    decision = v7.NextStep(step=step, why="because")
    mine = lab["route"](decision, state, cap)
    package = v7.run_supervise(state, model=RoleChat(structured={"NextStep": decision.model_dump()}), max_handoffs=cap)
    assert mine.goto == package.goto
    for key in ("next_step", "handoffs", "stop_reason", "notes"):
        assert mine.update.get(key) == package.update.get(key), key


def test_break_drops_the_count_and_the_stand_in_runs_to_the_limit(scripted, tmp_path, capsys):
    broken = lab_copy_dataflow(LAB, tmp_path, HANDOFF, '    update = {"next_step": step}\n')
    with pytest.raises(GraphRecursionError) as caught:
        runpy.run_path(str(broken), run_name="__main__")
    assert str(caught.value).splitlines()[0] == (
        "Recursion limit of 12 reached without hitting a stop condition. "
        "You can increase the limit by setting the `recursion_limit` config key."
    )
    out = capsys.readouterr().out.splitlines()
    assert "path supervise > billing > supervise" in out and "refund rows 1" in out  # the happy path still runs
    assert [line for line in out if line.startswith("  supervise -> handoff")][:2] == [
        "  supervise -> handoff None next billing",
        "  supervise -> handoff None next policy",
    ]


def test_the_cap_alone_sends_an_undecided_lead_to_the_writer_at_four(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    model = team_model(lead=never_settles())
    graph = lab["build_team"](lab["make_lead"](model, max_handoffs=4), model)
    thread = {"configurable": {"thread_id": "cap"}}
    graph.invoke({"ticket": T3005}, thread)
    values = graph.get_state(thread).values
    assert values["stop_reason"] == "handoff cap 4 reached" and values["next_step"] == "writer"
    assert len(refund_mod.read_refunds()) == 1  # the lab's own T-3005 row; the capped lead parked and wrote nothing
