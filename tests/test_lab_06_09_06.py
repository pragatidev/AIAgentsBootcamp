"""Lab 06.09.06 (25.9): compare typed by the student; max_handoffs=None on the stand-in team as the break. One
scripted model plays the team (lead billing then writer, the finding, the writer's reply) and the one agent (look
up, ask for the refund, answer). Every call is 100 tokens in and 10 out, so the table's ratio is known: the team
makes four calls, the one agent three."""

import re
import runpy
from pathlib import Path

import pytest
from langgraph.errors import GraphRecursionError
from langgraph.types import Command

import config
from dataflow.graphs.single_desk import approve_all, build_single_desk
from dataflow.graphs.v7_supervisor import build_v7_supervisor
from dataflow.patterns.meter import run_metered, total_bill
from tests.fixtures.arch_r2 import FINDING_1010, LEAD_BILLING_THEN_WRITER, T3005, RoleChat, UndecidedLead, team_and_single
from tests.fixtures.lg_r1 import lab_copy_dataflow

LAB = Path(__file__).resolve().parents[1] / "labs" / "06_09_06_overspawn_and_the_cap.py"
CAP = "undecided = build_v7_supervisor(model=UndecidedLead(chat), max_handoffs=MAX_HANDOFFS)\n"


def model() -> RoleChat:
    return RoleChat(by_role=team_and_single, structured={"NextStep": list(LEAD_BILLING_THEN_WRITER), "BillingFinding": FINDING_1010})


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(tmp_path / "refunds.jsonl"))
    chat = model()
    monkeypatch.setattr(config, "get_chat_model", lambda **k: chat)
    return chat


def test_table_ratio_climb_and_bill(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None"
    assert out[1] == "langchain-core 1.6.2" and out[2] == "langgraph 1.2.11"
    start = out.index("desk\tcalls\ttokens_in\ttokens_out\tseconds\tparked\trefund_rows\treply") + 1
    team, one = (line.split("\t") for line in out[start : start + 2])
    assert team[:4] == ["team", "4", "400", "40"] and team[5:7] == ["True", "1"]
    assert one[:4] == ["one agent", "3", "300", "30"] and one[5:7] == ["True", "1"]
    assert team[7] == "We reversed the extra charge on DF-1010. Sorry for the duplicate bill."
    assert one[7] == "Order DF-1010 was billed twice; the extra 22.0 is refunded."
    assert out[start + 2].startswith("team over one agent | calls 1.33x | tokens_in 1.33x | tokens_out 1.33x | seconds ")
    climb = [line for line in out if line.startswith("  handoff")]
    assert climb == [
        "  handoff 1 -> billing | usage_tokens 110",
        "  handoff 2 -> policy | usage_tokens 330",
        "  handoff 3 -> billing | usage_tokens 440",
        "  handoff 4 -> policy | usage_tokens 660",
        "  handoff 5 -> writer | usage_tokens 770",
    ]
    assert "stop_reason handoff cap 4 reached | next ('writer',)" in out
    # 4 + 3 for the table, then the stand-in team: five lead calls and two billing findings, parked at the writer
    assert re.fullmatch(r"bill calls=14 tokens_in=1400 tokens_out=140 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 14


def test_typed_compare_matches_the_meter_on_the_package_desks(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    lab["DESKS"][:] = [
        ("team", build_v7_supervisor(model=model()), lambda t: {"ticket": t}, lambda parked: "approve"),
        ("one agent", build_single_desk(model=model()), lambda t: {"messages": [{"role": "user", "content": t}]}, approve_all),
    ]
    mine = lab["compare"](T3005)
    by_hand = []
    for graph, inputs, approve in (
        (build_v7_supervisor(model=model()), {"ticket": T3005}, lambda parked: "approve"),
        (build_single_desk(model=model()), {"messages": [{"role": "user", "content": T3005}]}, approve_all),
    ):
        thread = {"configurable": {"thread_id": "by-hand"}}
        runs = [run_metered(graph, inputs, thread)]
        runs.append(run_metered(graph, Command(resume=approve(graph.get_state(thread).interrupts[0].value)), thread))
        by_hand.append(total_bill(runs))
    for row, bill in zip(mine, by_hand):
        assert (row["calls"], row["tokens_in"], row["tokens_out"]) == (bill["calls"], bill["tokens_in"], bill["tokens_out"])
        assert row["parked"] is True and row["refund_rows"] == 1


def test_stand_in_lead_bills_every_real_call():
    inner = model()
    team = build_v7_supervisor(model=UndecidedLead(inner), max_handoffs=4)
    bill = run_metered(team, {"ticket": T3005}, {"configurable": {"thread_id": "u"}})
    assert bill["path"] == ["supervise", "billing", "supervise", "policy", "supervise", "billing", "supervise", "policy", "supervise"]
    assert (bill["calls"], inner.calls) == (7, 7)  # five lead calls, two findings: every one a call to the inner model


def test_break_no_cap_climbs_to_the_recursion_limit(scripted, tmp_path, capsys):
    broken = lab_copy_dataflow(LAB, tmp_path, CAP, CAP.replace("max_handoffs=MAX_HANDOFFS", "max_handoffs=None"))
    with pytest.raises(GraphRecursionError) as caught:
        runpy.run_path(str(broken), run_name="__main__")
    assert str(caught.value).splitlines()[0] == (
        "Recursion limit of 12 reached without hitting a stop condition. "
        "You can increase the limit by setting the `recursion_limit` config key."
    )
    out = capsys.readouterr().out.splitlines()
    assert re.fullmatch(
        r"stopped by the recursion limit; what it cost before it stopped: bill calls=9 tokens_in=900 tokens_out=90 seconds=\d+\.\d",
        next(line for line in out if line.startswith("stopped by")),
    )
    climb = [line for line in out if line.startswith("  handoff")]
    assert len(climb) == 6 and climb[-1].startswith("  handoff 6 -> policy | usage_tokens ")
    assert not any(line.startswith("bill ") for line in out)
