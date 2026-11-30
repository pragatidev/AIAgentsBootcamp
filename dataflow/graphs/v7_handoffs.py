"""DataFlow v7, handoffs: one agent that changes role when the conversation moves to billing (Lab 25.8).

The docs' "single agent with middleware" handoff. One create_agent holds every tool. A state key, active_agent,
says who has the conversation: triage (the default) or billing. transfer_to_billing is a tool that returns a
Command: it answers its own tool call with a ToolMessage and sets active_agent to billing. by_active_agent is a
@wrap_model_call middleware that, before every model call, gives the model the prompt and the tools of the agent
that has the conversation. One thread holds the whole conversation, so the checkpointer keeps every handoff.

The middleware is a guide: it decides what the model is shown. It is not a control: on this pin a tool the
middleware hid still runs if the model asks for it by name, because the tools node holds every tool the agent
was built with (Lab 25.8's second run shows it). So the
refund tool carries its own guard, one line that refuses unless billing has the conversation, before it parks
the refund for a person with interrupt and writes it only on approve.
"""

from __future__ import annotations

import json
from typing import Any

from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import ModelRequest, wrap_model_call
from langchain.tools import ToolRuntime, tool
from langchain_core.messages import SystemMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, interrupt
from typing_extensions import NotRequired

from config import get_chat_model
from dataflow.tools.orders import lookup_order
from dataflow.tools.refund import decline_refund, issue_refund

__all__ = [
    "BILLING_SYSTEM",
    "PROMPTS",
    "REFUND_REFUSED",
    "TOOLS_BY_AGENT",
    "TRIAGE_SYSTEM",
    "HandoffState",
    "build_handoff_desk",
    "by_active_agent",
    "propose_refund",
    "transfer_to_billing",
]

TRIAGE_SYSTEM = (
    "You are the DataFlow triage agent. You talk to the customer first. Look up the order the message names "
    "with lookup_order. If the message is about a charge, a bill or a refund, call transfer_to_billing: the "
    "billing agent takes over the conversation. Answer anything else yourself in two sentences."
)

BILLING_SYSTEM = (
    "You are the DataFlow billing agent. Triage handed this conversation to you. Read the order row already in "
    "the conversation. If the customer was billed twice on that order, call propose_refund with the order id and "
    "the amount from the row: a person approves it before it is written. Then tell the customer in two sentences "
    "what happens next."
)

PROMPTS = {"triage": TRIAGE_SYSTEM, "billing": BILLING_SYSTEM}
TOOLS_BY_AGENT = {"triage": ("lookup_order", "transfer_to_billing"), "billing": ("lookup_order", "propose_refund")}
REFUND_REFUSED = "Refused: only the billing agent may propose a refund. Transfer the conversation to billing first."


class HandoffState(AgentState):
    """The agent's state plus who has the conversation. No value means triage."""

    active_agent: NotRequired[str]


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


def build_handoff_desk(model: Any = None, checkpointer: Any = None):
    """One agent, every tool, the middleware that picks the role, and a checkpointer so one thread keeps it all."""
    return create_agent(
        model or get_chat_model(),
        tools=[lookup_order, transfer_to_billing, propose_refund],
        middleware=[by_active_agent],
        state_schema=HandoffState,
        checkpointer=checkpointer or InMemorySaver(),
        name="handoff_desk",
    )
