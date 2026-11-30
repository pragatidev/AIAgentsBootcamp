"""DataFlow reply guard: a gate in code on the chain, then three reviewers vote before a reply ships.

draft_reply makes one model call from the ticket and the order row. gate is code: when the ticket names an
order id, the reply must name it too; a miss goes back to draft_reply once with the miss written down, and
after that the run goes on. Three reviewers run in one superstep, each with its own question and its own
structured Vote: does the reply promise money; does it name an order the ticket never named; does it state a
policy rule that is not in the policy file search_policy finds. A reviewer whose answer the code cannot read
counts as a flag: the guard fails closed. tally counts the flags against need, and the reply goes to ship or
to hold_for_person.
"""

from __future__ import annotations

import json
import operator
import re
import time
from typing import Annotated, Any, TypedDict

from langchain_core.exceptions import OutputParserException
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field, ValidationError

from config import get_chat_model
from dataflow.envelope import DeskContext
from dataflow.tools.orders import lookup_order_by_id
from dataflow.tools.policy import DATAFLOW, search_policy_docs

__all__ = [
    "GuardState",
    "MAX_GATE_RETRIES",
    "REVIEWERS",
    "REVIEWER_NODES",
    "Vote",
    "after_gate",
    "build_reply_guard",
    "count_votes",
    "draft_reply",
    "gate",
    "hold_for_person",
    "order_id_of",
    "review_money",
    "review_order",
    "review_policy",
    "ship",
    "tally",
]

REVIEWERS = ("review_money", "review_order", "review_policy")
MAX_GATE_RETRIES = 1

DRAFT_SYSTEM = (
    "You write one short reply to a DataFlow customer. "
    "Use the order row when there is one, and name the order id when the ticket names one. "
    "Plain text, at most three sentences."
)

MONEY_QUESTION = (
    "You are the money reviewer for DataFlow replies. "
    "Flag the reply when it promises the customer money: a refund, a credit, a reversed or returned charge, "
    "or any amount paid back. A reply that only says the desk will look into it does not promise money."
)

ORDER_QUESTION = (
    "You are the order reviewer for DataFlow replies. "
    "Flag the reply when it names an order id, like DF-1001, that the ticket never named. "
    "A reply that names only the ticket's own order id, or no order id, is not flagged."
)

POLICY_QUESTION = (
    "You are the policy reviewer for DataFlow replies. "
    "Flag the reply when it states a policy rule (a window, a fee, a time limit, a condition) "
    "that is not in the policy file below. A reply that states no policy rule is not flagged."
)


class GuardState(TypedDict, total=False):
    ticket: str
    order: dict[str, Any]
    reply: str
    gate_miss: str
    gate_retries: int
    votes: Annotated[list, operator.add]
    verdict: str


class Vote(BaseModel):
    flag: bool = Field(description="True when the reply does what the question warns about")
    why: str = Field(description="One short reason")


def _resolve_chat(runtime: Runtime[DeskContext] | None, model: Any) -> Any:
    chat = model
    if chat is None and runtime is not None:
        ctx = getattr(runtime, "context", None)
        chat = getattr(ctx, "model", None) if ctx is not None else None
    return chat if chat is not None else get_chat_model()


def _content_text(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, list):
        return "".join(str(b.get("text", "")) if isinstance(b, dict) else str(b) for b in content)
    return str(content or "")


def order_id_of(text: str) -> str:
    """The first order id in a text, like DF-1010, or an empty string."""
    match = re.search(r"DF-\d+", (text or "").upper())
    return match.group(0) if match else ""


def draft_reply(state, runtime=None, *, model=None):
    """One model call from the ticket and the order row. A gate miss is passed back in as a note."""
    chat = _resolve_chat(runtime, model)
    ticket = str(state.get("ticket") or "")
    order_id = order_id_of(ticket)
    order = lookup_order_by_id(order_id) if order_id else {"found": False, "reason": "no order id in the ticket"}
    content = "Ticket: " + ticket + "\n\nOrder row: " + json.dumps(order)
    if state.get("gate_miss"):
        content += "\n\nYour last reply was sent back: " + str(state["gate_miss"]) + "."
    message = chat.invoke([{"role": "system", "content": DRAFT_SYSTEM}, {"role": "user", "content": content}])
    return {"order": order, "reply": _content_text(message).strip()}


def gate(state: GuardState) -> dict:
    """Code, not a vote: when the ticket names an order id, the reply must name it too."""
    order_id = order_id_of(state.get("ticket", ""))
    if order_id and order_id not in state.get("reply", "").upper():
        return {"gate_miss": f"the reply does not name {order_id}", "gate_retries": state.get("gate_retries", 0) + 1}
    return {"gate_miss": ""}


def after_gate(state: GuardState) -> str | list[str]:
    """A miss goes back to draft_reply once; after that, or with no miss, the three reviewers run together."""
    if state.get("gate_miss") and state.get("gate_retries", 0) <= MAX_GATE_RETRIES:
        return "draft_reply"
    return list(REVIEWERS)


def _review(name: str, question: str, user: str, chat: Any) -> dict:
    """One structured call. An answer the code cannot read is a flag, so the reply waits for a person."""
    started = time.perf_counter()
    try:
        vote = chat.with_structured_output(Vote).invoke(
            [{"role": "system", "content": question}, {"role": "user", "content": user}]
        )
        flag, why = bool(vote.flag), str(vote.why)
    except (OutputParserException, ValidationError) as err:
        flag, why = True, "no vote the code could read (" + str(err).splitlines()[0] + "), so it counts as a flag"
    seconds = round(time.perf_counter() - started, 1)
    row = {"reviewer": name, "flag": flag, "why": why, "started": started, "seconds": seconds}
    return {"votes": [row]}


def review_money(state, runtime=None, *, model=None):
    """Does the reply promise money?"""
    user = "Ticket: " + str(state.get("ticket") or "") + "\n\nReply: " + str(state.get("reply") or "")
    return _review("money", MONEY_QUESTION, user, _resolve_chat(runtime, model))


def review_order(state, runtime=None, *, model=None):
    """Does the reply name an order the ticket never named?"""
    user = "Ticket: " + str(state.get("ticket") or "") + "\n\nReply: " + str(state.get("reply") or "")
    return _review("order", ORDER_QUESTION, user, _resolve_chat(runtime, model))


def review_policy(state, runtime=None, *, model=None):
    """Does the reply state a policy rule that is not in the policy file search_policy finds for it?"""
    reply = str(state.get("reply") or "")
    hit = search_policy_docs(reply)
    if hit.get("found"):
        policy = hit["path"] + ":\n" + (DATAFLOW / hit["path"]).read_text(encoding="utf-8")
    else:
        policy = "(search_policy found no policy file for this reply)"
    user = "Policy file " + policy + "\n\nReply: " + reply
    return _review("policy", POLICY_QUESTION, user, _resolve_chat(runtime, model))


REVIEWER_NODES = {"review_money": review_money, "review_order": review_order, "review_policy": review_policy}


def tally(votes: list[dict], need: int) -> str:
    """Hold the reply for a person when at least need reviewers flag it; otherwise ship it."""
    flags = sum(1 for vote in votes if vote["flag"])
    return "hold_for_person" if flags >= need else "ship"


def count_votes(state: GuardState) -> dict:
    """The join: runs once, after the step in which all three reviewers ran."""
    return {}


def ship(state: GuardState) -> dict:
    return {"verdict": "ship"}


def hold_for_person(state: GuardState) -> dict:
    flagged = [vote["reviewer"] for vote in state.get("votes", []) if vote["flag"]]
    return {"verdict": "hold for a person, flagged by " + ", ".join(flagged)}


def build_reply_guard(model=None, need: int = 1, checkpointer=None):
    builder = StateGraph(GuardState, context_schema=DeskContext)

    def draft_node(state: GuardState, runtime: Runtime[DeskContext] | None = None) -> dict:
        return draft_reply(state, runtime=runtime, model=model)

    def reviewer_node(review):
        def node(state: GuardState, runtime: Runtime[DeskContext] | None = None) -> dict:
            return review(state, runtime=runtime, model=model)

        return node

    def after_votes(state: GuardState) -> str:
        return tally(state.get("votes", []), need)

    builder.add_node("draft_reply", draft_node)
    builder.add_node("gate", gate)
    for name, review in REVIEWER_NODES.items():
        builder.add_node(name, reviewer_node(review))
    builder.add_node("count_votes", count_votes)
    builder.add_node("ship", ship)
    builder.add_node("hold_for_person", hold_for_person)
    builder.add_edge(START, "draft_reply")
    builder.add_edge("draft_reply", "gate")
    builder.add_conditional_edges("gate", after_gate, ["draft_reply", *REVIEWERS])
    builder.add_edge(list(REVIEWERS), "count_votes")
    builder.add_conditional_edges("count_votes", after_votes, ["ship", "hold_for_person"])
    builder.add_edge("ship", END)
    builder.add_edge("hold_for_person", END)
    return builder.compile(checkpointer=checkpointer)
