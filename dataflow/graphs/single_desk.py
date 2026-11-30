"""DataFlow, one agent: the single desk Lab 25.9 measures the team against.

One create_agent with the tools the v7 team uses between its specialists and its writer: lookup_order (billing
reads the order row), search_policy (the policy specialist's search) and issue_refund (the writer's refund).
HumanInTheLoopMiddleware parks every issue_refund call for a person before it runs, as the team's writer parks
before it writes, so both desks stop at the same gate and resume the same way. It is the cheaper pattern every
multi-agent design is weighed against: one agent with the right tools.
"""

from __future__ import annotations

from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langgraph.checkpoint.memory import InMemorySaver

from config import get_chat_model
from dataflow.tools.orders import lookup_order
from dataflow.tools.policy import search_policy
from dataflow.tools.refund import issue_refund

__all__ = ["SINGLE_SYSTEM", "approve_all", "build_single_desk"]

SINGLE_SYSTEM = (
    "You are the DataFlow support desk. Look up the order a ticket names with lookup_order. Use search_policy "
    "for a rules question. If the customer was billed twice on an order, call issue_refund with the order id, "
    "the amount from the order row and a short reason: a person approves it before it is written. Then reply "
    "to the customer in two sentences that name the order id and what the desk did. Do not invent an order id."
)


def build_single_desk(model: Any = None, checkpointer: Any = None):
    """One agent, the team's tools, every refund parked for a person, one thread per conversation."""
    return create_agent(
        model or get_chat_model(),
        tools=[lookup_order, search_policy, issue_refund],
        system_prompt=SINGLE_SYSTEM,
        middleware=[HumanInTheLoopMiddleware(interrupt_on={"issue_refund": {"allowed_decisions": ["approve", "reject"]}})],
        checkpointer=checkpointer or InMemorySaver(),
        name="single_desk",
    )


def approve_all(interrupt_value: Any) -> dict:
    """The resume a person sends to approve every action the middleware parked."""
    requests = (interrupt_value or {}).get("action_requests") or []
    return {"decisions": [{"type": "approve"} for _ in requests]}
