# %%
"""Lab 25.8: hand the conversation to billing, and keep the refund in one place.

What we build: one DataFlow agent that changes role, the docs' "single agent with middleware" handoff. One
create_agent holds every tool, and a state key, active_agent, says who has the conversation: triage, or billing.
You type transfer_to_billing, a tool that returns a Command: it answers its own tool call with a ToolMessage and
sets active_agent to billing. You type by_active_agent, a @wrap_model_call middleware that, before every model
call, gives the model the prompt and the tools of the agent that has the conversation. And you type the guard,
the first line of the refund tool, which refuses unless billing has the conversation. The refund then parks for a
person with interrupt and is written only on approve. T-3005 runs on one thread, oldest step first.

What you learn: a handoff moves the conversation, not a task card. The tool's Command must answer the tool call,
because every tool call needs its tool message, and it changes one state key; the graph does not change, the same
loop simply behaves as another agent. The middleware is a guide: it decides what the model is shown. It is not a
control: on this pin a tool the middleware hid still runs if the model asks for it by name. The guard in the
tool is the control, so the refund is proposed in one place only. One thread id keeps every handoff in the
checkpointer, so the history can be walked.

What will be true on your screen (lecture 25.8): the model line and the versions, then T-3005: the path, the
parked payload asking a person to approve the refund on DF-1010, the thread's history oldest first with
active_agent changing from triage to billing, the resume with approve, the reply and one refund row. Then a
stand-in from the course's test fixtures, named and labelled: a scripted triage model that asks for the refund
tool on its first turn, though the middleware never showed it that tool. The tool runs, and the guard refuses:
no park, no new row. Last the bill for the real run. With the break, the stand-in's request parks a refund for a
person while triage still has the conversation: a refund proposed before billing ever looked.
"""

from importlib.metadata import version
from pathlib import Path
import json
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langchain.agents import create_agent
from langchain.agents.middleware import ModelRequest, wrap_model_call
from langchain.tools import ToolRuntime, tool
from langchain_core.messages import SystemMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, interrupt

import config
from dataflow.graphs.v7_handoffs import PROMPTS, REFUND_REFUSED, TOOLS_BY_AGENT, HandoffState
from dataflow.patterns.meter import bill_line, run_metered, total_bill
from dataflow.tools.orders import lookup_order
from dataflow.tools.refund import decline_refund, get_refunds_path, issue_refund, read_refunds
from tests.fixtures.arch_r2 import impatient_triage

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))


# %%
# TYPE THIS: transfer_to_billing, by_active_agent and propose_refund. The signatures and docstrings are given;
# you type the rest. The package's finished version is in dataflow/graphs/v7_handoffs.py (lines 70 to 97).
@tool
def transfer_to_billing(runtime: ToolRuntime) -> Command:
    """Hand this conversation to the billing agent. Call it when the customer's message is about a charge,
    a bill or a refund."""
    answer = ToolMessage(content="Transferred to billing. The billing agent has the conversation now.",
                         tool_call_id=runtime.tool_call_id)
    return Command(update={"messages": [answer], "active_agent": "billing"})


@wrap_model_call
def by_active_agent(request: ModelRequest, handler):
    """Before every model call: the prompt and the tools of the agent that has the conversation."""
    agent = request.state.get("active_agent") or "triage"
    tools = [t for t in request.tools if t.name in TOOLS_BY_AGENT[agent]]
    return handler(request.override(system_message=SystemMessage(content=PROMPTS[agent]), tools=tools))


@tool
def propose_refund(order_id: str, amount: float, runtime: ToolRuntime) -> str:
    """Propose a refund on an order. A person approves it before it is written."""
    if runtime.state.get("active_agent") != "billing": return REFUND_REFUSED  # the guard
    question = "Approve this refund of " + str(float(amount)) + " on order " + order_id + "?"
    decision = interrupt({"action": "refund", "order_id": order_id, "amount": float(amount), "question": question})
    if str(decision).strip().lower() != "approve":
        row = decline_refund.invoke({"order_id": order_id, "reason": "reviewer did not approve"})
        return "Declined: " + json.dumps(row)
    row = issue_refund.invoke({"order_id": order_id, "amount": float(amount), "reason": "reviewer approved"})
    return "Refund written: " + json.dumps(row)


# BREAK: in propose_refund, delete the guard line (the one marked # the guard) and run. T-3005 runs as before,
# because there billing proposes the refund. The stand-in triage model asks for propose_refund on its first turn,
# and now nothing stops it: the run parks, asking a person to approve a refund on DF-1010 while active_agent is
# still triage. A refund proposed before billing ever looked, and the person at the gate is the only check left.
# Put it back and run.

# %%
# Given, and walked line by line: the desk. One create_agent with every tool, your middleware, the state with
# active_agent, and a checkpointer, so one thread keeps the whole conversation. The package's copy is
# build_handoff_desk (dataflow/graphs/v7_handoffs.py, lines 100 to 109).
def build_desk(model):
    return create_agent(
        model,
        tools=[lookup_order, transfer_to_billing, propose_refund],
        middleware=[by_active_agent],
        state_schema=HandoffState,
        checkpointer=InMemorySaver(),
        name="handoff_desk",
    )


def said(message) -> str:
    """One short line for a message: who spoke, and the tool it asked for or answered."""
    if message.type == "ai" and message.tool_calls:
        return "ai asks " + ", ".join(call["name"] + " " + json.dumps(call["args"]) for call in message.tool_calls)
    if message.type == "tool":
        return "tool " + message.name + ": " + " ".join(str(message.content).split())[:90]
    return message.type + ": " + " ".join(message.text.split())[:90]


# %%
rows = [json.loads(line) for line in (root / "dataflow" / "data" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()]
T3005 = next(row["text"] for row in rows if row["ticket_id"] == "T-3005")
refunds_path = get_refunds_path()
if refunds_path.exists():
    refunds_path.unlink()

print("ticket T-3005", T3005)
desk = build_desk(chat)
thread = {"configurable": {"thread_id": "lab-25-8"}}
bills = [run_metered(desk, {"messages": [{"role": "user", "content": T3005}]}, thread)]
print("path", " > ".join(bills[0]["path"]))
state = desk.get_state(thread)
if state.interrupts:
    print("parked, payload", state.interrupts[0].value)
print("history oldest first, one thread")
for snap in reversed(list(desk.get_state_history(thread))):
    messages = snap.values.get("messages") or []
    last = said(messages[-1]) if messages else "(nothing yet)"
    print("  step", snap.metadata.get("step"), "| active_agent", snap.values.get("active_agent", "triage (no value yet)"), "| next", snap.next, "|", last)
if state.interrupts:
    bills.append(run_metered(desk, Command(resume="approve"), thread))
    print("resumed with approve, path", " > ".join(bills[-1]["path"]))
final = desk.get_state(thread).values
print("active_agent", final.get("active_agent"))
print("reply", said(final["messages"][-1]))
print("refund rows", len(read_refunds()))

# %%
# A stand-in from the course's test fixtures (tests/fixtures/arch_r2.py, impatient_triage), labelled: a scripted
# triage model that asks for propose_refund on its first turn. The middleware never shows triage that tool. It
# never calls a real model, so it is not in the bill.
print("stand-in: a scripted triage model that asks for the refund tool first (tests/fixtures/arch_r2.py, impatient_triage)")
print("  the middleware shows triage", list(TOOLS_BY_AGENT["triage"]))
stand_in = build_desk(impatient_triage())
stand_thread = {"configurable": {"thread_id": "lab-25-8-stand-in"}}
stand_in.invoke({"messages": [{"role": "user", "content": T3005}]}, stand_thread)
after = stand_in.get_state(stand_thread)
for message in after.values["messages"][1:]:
    print("  " + said(message))
print("  active_agent", after.values.get("active_agent", "triage (no value yet)"))
if after.interrupts:
    print("  parked, payload", after.interrupts[0].value)
else:
    print("  parked no")
print("  refund rows", len(read_refunds()))

# %%
print(bill_line(total_bill(bills)))
