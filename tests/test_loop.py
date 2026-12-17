"""The loop class matches the fixture loop."""

from dataflow.agent.loop import AgentLoop, run_loop
from dataflow.tools.escalate import escalate_to_human
from dataflow.tools.orders import lookup_order_from_ticket
from dataflow.tools.policy import read_policy

TOOLS = {
    "orders": lookup_order_from_ticket,
    "policy": read_policy,
    "escalate": escalate_to_human,
}


def test_class_matches_function():
    ticket = "Can I return order DF-1001?"
    a = run_loop(ticket, TOOLS)
    b = AgentLoop(TOOLS).run(ticket)
    assert a["ticket"] == b["ticket"]
    assert [s["action"] for s in a["steps"]] == [s["action"] for s in b["steps"]]
