"""Lab 12.00.03 (24.3): the meter typed by the student, nine runs on three shapes, the bill read off the last
message as the break. Every scripted call reports 100 tokens in and 10 out, so each bill is known in advance."""

import re
import runpy
from pathlib import Path

import pytest
from langchain_core.messages import HumanMessage

import config
from dataflow.graphs.v1_triage import build_v1_triage
from dataflow.graphs.v2_route import build_v2_route
from dataflow.graphs.v2_tools import build_v2_tools
from dataflow.patterns import meter
from tests.fixtures.arch_r1 import ScriptedChat, route_by_ticket, tool_request
from tests.fixtures.lg_r1 import lab_copy_dataflow

LAB = Path(__file__).resolve().parents[1] / "labs" / "12_00_03_three_shapes_and_the_bill.py"
BILL_LINE = '    bill = {"calls": counter.calls, "tokens_in": counter.tokens_in, "tokens_out": counter.tokens_out}\n'
T3005 = "You billed me twice for order DF-1010. Please reverse the extra charge."


def _agent_script() -> list:
    """One tool request and one answer per ticket, in the lab's order: T-3002, T-3003, T-3005."""
    return [
        tool_request("lookup_order", order_id="DF-1002"),
        "Order DF-1002 is in transit.",
        tool_request("search_policy", question="return window"),
        "The return window is 30 days from delivery.",
        tool_request("lookup_order", order_id="DF-1010"),
        "Order DF-1010 is returned; we will look at the second charge.",
    ]


@pytest.fixture
def scripted(monkeypatch):
    model = ScriptedChat(replies=_agent_script(), structured={"RouteDecision": route_by_ticket})
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return model


def _rows(out: list[str]) -> list[list[str]]:
    start = out.index("shape\tticket\tpath\tcalls\ttokens_in\ttokens_out\tseconds") + 1
    return [line.split("\t") for line in out[start : start + 9]]


def test_meter_sees_the_structured_call_and_every_lap():
    chat = ScriptedChat(structured={"RouteDecision": {"route": "orders"}})
    chain = meter.run_metered(build_v1_triage(model=chat), {"ticket": T3005})
    assert chain["path"] == ["classify", "lookup", "reply"]
    assert (chain["calls"], chain["tokens_in"], chain["tokens_out"]) == (1, 100, 10)
    assert "messages" not in chain["state"]
    agent_model = ScriptedChat(replies=[tool_request("lookup_order", order_id="DF-1010"), "done"])
    agent = meter.run_metered(build_v2_tools(model=agent_model), {"messages": [HumanMessage(content=T3005)]})
    assert agent["path"] == ["agent", "tools", "agent"]
    assert (agent["calls"], agent["tokens_in"], agent["tokens_out"]) == (2, 200, 20)
    assert meter.last_message_bill(agent["state"]) == {"calls": 1, "tokens_in": 100, "tokens_out": 10}
    assert re.fullmatch(r"bill calls=2 tokens_in=200 tokens_out=20 seconds=\d+\.\d", meter.bill_line(agent))


def test_lab_prints_nine_rows_the_pins_and_the_bill(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model ScriptedChat None"
    assert out[1] == "langchain-core 1.6.2" and out[2] == "langgraph 1.2.11"
    rows = _rows(out)
    assert [row[:6] for row in rows] == [
        ["chain", "T-3002", "classify > lookup > reply", "1", "100", "10"],
        ["chain", "T-3003", "classify > lookup > reply", "1", "100", "10"],
        ["chain", "T-3005", "classify > lookup > reply", "1", "100", "10"],
        ["router", "T-3002", "classify > orders_desk", "1", "100", "10"],
        ["router", "T-3003", "classify > policy_desk", "1", "100", "10"],
        ["router", "T-3005", "classify > orders_desk", "1", "100", "10"],
        ["agent", "T-3002", "agent > tools > agent", "2", "200", "20"],
        ["agent", "T-3003", "agent > tools > agent", "2", "200", "20"],
        ["agent", "T-3005", "agent > tools > agent", "2", "200", "20"],
    ]
    pins = out[out.index("paths a test can pin") + 1 : out.index("paths a test can pin") + 4]
    assert pins == ["chain 1", "router 3", "agent outcome and cap (recursion_limit 10)"]
    assert re.fullmatch(r"bill calls=12 tokens_in=1200 tokens_out=120 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 12


def test_typed_meter_matches_the_package(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    for build, inputs in (
        (build_v1_triage, {"ticket": T3005}),
        (build_v2_route, {"ticket": T3005}),
        (build_v2_tools, {"messages": [HumanMessage(content=T3005)]}),
    ):
        mine = lab["run_metered"](build(model=_fresh()), inputs)
        package = meter.run_metered(build(model=_fresh()), inputs)
        for key in ("path", "calls", "tokens_in", "tokens_out"):
            assert mine[key] == package[key], key


def _fresh() -> ScriptedChat:
    return ScriptedChat(
        replies=[tool_request("lookup_order", order_id="DF-1010"), "done"],
        structured={"RouteDecision": {"route": "orders"}},
    )


def test_break_reads_the_last_message_and_undercounts(scripted, tmp_path, capsys):
    broken = lab_copy_dataflow(LAB, tmp_path, BILL_LINE, "    bill = last_message_bill(state)\n")
    runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    counted = [row[3:6] for row in _rows(out)]
    assert counted == [["0", "0", "0"]] * 6 + [["1", "100", "10"]] * 3
    assert re.fullmatch(r"bill calls=3 tokens_in=300 tokens_out=30 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 12  # the model was called twelve times; the broken bill says three
