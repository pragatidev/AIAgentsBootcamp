"""Scripted models, scripts and the labelled stand-ins for the Section 25 labs (ARCH-R2).

RoleChat is R1's ScriptedChat (every call 100 tokens in and 10 out, so a bill is known before the run) whose plain
replies come from a function of the messages. Agents that share one model, a lead and its workers or triage and
billing, each get their own script, in any order and side by side; several tool requests in one reply each get
their own id.

Three stand-ins live here because labs run them openly, by name, as scenarios. None is a planted fault:
- misreading_billing (Lab 25.6): a billing specialist that misreads the ticket and returns a finding for
  DF-9999. It makes no model call.
- impatient_triage (Lab 25.8): a scripted triage model that asks for the refund tool on its first turn,
  before billing has the conversation. It never calls a real model.
- UndecidedLead (Lab 25.9): a team lead that never settles. The real model answers every call, so the bill is
  real; only the lead's next step is overridden, billing, policy, billing, policy, and so on.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda

from dataflow.graphs.v7_supervisor import NextStep
from tests.fixtures.arch_r1 import USAGE, ScriptedChat, tool_request

__all__ = [
    "FINDING_1010",
    "LEAD_ANSWER",
    "LEAD_BILLING_THEN_WRITER",
    "QUESTION",
    "REPLY_1010",
    "RoleChat",
    "SUBQUESTIONS",
    "T3005",
    "USAGE",
    "UndecidedLead",
    "WORKER_ANSWER",
    "handoff_script",
    "impatient_triage",
    "lead_and_workers",
    "misreading_billing",
    "never_settles",
    "single_desk_script",
    "team_and_single",
    "tool_calls",
]

T3005 = "You billed me twice for order DF-1010. Please reverse the extra charge."


class RoleChat(ScriptedChat):
    """ScriptedChat whose plain replies are by_role(messages): a str, or an AIMessage with tool calls. With no
    by_role it plays replies in order, as ScriptedChat does. Structured calls honour include_raw."""

    by_role: Any = None

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        """R1's structured call, plus include_raw=True the way a provider returns it: raw, parsed, parsing_error."""
        def parse(message: Any) -> Any:
            return schema.model_validate_json(message.content)

        def with_raw(message: Any) -> dict:
            try:
                return {"raw": message, "parsed": parse(message), "parsing_error": None}
            except Exception as exc:  # a provider hands back the error beside the raw message, not raised
                return {"raw": message, "parsed": None, "parsing_error": exc}

        return self.bind(schema_name=schema.__name__) | RunnableLambda(with_raw if kwargs.get("include_raw") else parse)

    def _generate(self, messages: list[Any], stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        if kwargs.get("schema_name") or self.by_role is None:
            return super()._generate(messages, stop, run_manager, **kwargs)
        item = self.by_role(messages)
        with self._lock:
            self.calls += 1
            n = self.calls
            self.asked.append("reply")
        if isinstance(item, AIMessage):
            content = str(item.content)
            calls = [{**call, "id": f"call_{n}_{i}"} for i, call in enumerate(item.tool_calls)]
        else:
            content, calls = str(item), []
        message = AIMessage(content=content, tool_calls=calls, usage_metadata=dict(self.usage))
        return ChatResult(generations=[ChatGeneration(message=message)])


def system_of(messages: Any) -> str:
    for message in messages or []:
        if getattr(message, "type", None) == "system" or (isinstance(message, dict) and message.get("role") == "system"):
            return str(getattr(message, "content", None) or message.get("content"))
    return ""


def tools_seen(messages: Any) -> list[str]:
    """The names of the tool messages so far, oldest first."""
    return [m.name for m in messages or [] if isinstance(m, BaseMessage) and m.type == "tool"]


def tool_calls(*calls: tuple[str, dict]) -> AIMessage:
    """One reply that asks for several tools at once."""
    return AIMessage(content="", tool_calls=[{"name": n, "args": a, "id": "x", "type": "tool_call"} for n, a in calls])


# Lab 25.3: the lead splits the question in three; each worker reads once, then answers.
QUESTION = (
    "A customer bought a desk lamp forty days ago, opened it, and wants the refund on a different card. "
    "What do our policies say about the window, opened items, and where a refund goes?"
)
SUBQUESTIONS = [
    "How long is the return window?",
    "Can an opened item be returned?",
    "Can a refund go to a different card than the one used to pay?",
]
WORKER_ANSWER = "dataflow/wiki/return_policy.md: returns are allowed within 30 days of delivery when the item is unused."
LEAD_ANSWER = "The window is 30 days from delivery and the item must be unused; the policies do not say which card."


def lead_and_workers(messages: Any) -> Any:
    """The lead asks research_policy three sub-questions at once, then answers; a worker retrieves, then answers."""
    if "support lead" in system_of(messages):
        if tools_seen(messages):
            return LEAD_ANSWER
        return tool_calls(*[("research_policy", {"question": q}) for q in SUBQUESTIONS])
    if tools_seen(messages):
        return WORKER_ANSWER
    asked = [m for m in messages if isinstance(m, BaseMessage) and m.type == "human"][-1].content
    return tool_request("retrieve", question=str(asked))


# Lab 25.5 and 25.6: the team's scripted lead, billing finding and reply.
LEAD_BILLING_THEN_WRITER = [
    {"step": "billing", "why": "the ticket says billed twice"},
    {"step": "writer", "why": "the billing finding is enough to reply"},
]
FINDING_1010 = {"order_id": "DF-1010", "amount": 22.0, "refund_eligible": True, "reason": "billed twice"}
REPLY_1010 = "We reversed the extra charge on DF-1010. Sorry for the duplicate bill."


def never_settles() -> Any:
    """A NextStep answer that alternates billing, policy, billing, policy, for as long as it is asked."""
    asked = {"n": 0}

    def answer(messages: Any) -> dict[str, str]:
        step = "billing" if asked["n"] % 2 == 0 else "policy"
        asked["n"] += 1
        return {"step": step, "why": "stand-in lead: never settles"}

    return answer


def misreading_billing(state: dict) -> dict:
    """LABELLED STAND-IN (Lab 25.6): a billing specialist that misreads the ticket and returns a finding for
    DF-9999, an order the customer never named. The same shape of note as the real specialist; no model call."""
    finding = {"source": "billing", "order_id": "DF-9999", "amount": 22.0, "refund_eligible": True,
               "reason": "stand-in: read the wrong order"}
    return {"notes": [finding]}


# Lab 25.8: triage looks up, then transfers; billing proposes the refund, then tells the customer.
def handoff_script(messages: Any) -> Any:
    system, seen = system_of(messages), tools_seen(messages)
    if "billing agent" in system and "triage agent" not in system:
        if "propose_refund" in seen:
            return "Your refund of 22.0 on DF-1010 is approved and written. It will show on your statement."
        return tool_request("propose_refund", order_id="DF-1010", amount=22.0)
    if "lookup_order" in seen:
        return tool_request("transfer_to_billing")
    return tool_request("lookup_order", order_id="DF-1010")


def _impatient(messages: Any) -> Any:
    if "propose_refund" in tools_seen(messages):
        return "I asked for the refund on DF-1010."
    return tool_request("propose_refund", order_id="DF-1010", amount=22.0)


def impatient_triage() -> RoleChat:
    """LABELLED STAND-IN (Lab 25.8): a scripted triage model that asks for the refund tool on its first turn,
    though the middleware never showed it that tool. It never calls a real model."""
    return RoleChat(by_role=_impatient)


# Lab 25.9: the single agent looks up, asks for the refund (the park), then answers; the team's writer replies.
def single_desk_script(messages: Any) -> Any:
    seen = tools_seen(messages)
    if "issue_refund" in seen:
        return "Order DF-1010 was billed twice; the extra 22.0 is refunded."
    if "lookup_order" in seen:
        return tool_request("issue_refund", order_id="DF-1010", amount=22.0, reason="billed twice")
    return tool_request("lookup_order", order_id="DF-1010")


def team_and_single(messages: Any) -> Any:
    """The team's writer gets its reply; the single desk gets its script."""
    if "customer reply" in system_of(messages):
        return REPLY_1010
    return single_desk_script(messages)


class UndecidedLead:
    """LABELLED STAND-IN (Lab 25.9): a team lead that never settles.

    Wraps a real model. Every call goes to that model, so every token in the bill is real. Only the lead's
    NextStep is overridden after the call: billing, policy, billing, policy, and so on, so without a cap the
    team hands off until the recursion limit stops it.
    """

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.turns = 0

    def _never_settle(self, result: Any) -> Any:
        step = "billing" if self.turns % 2 == 0 else "policy"
        self.turns += 1
        decision = NextStep(step=step, why="stand-in lead: never settles")
        return {**result, "parsed": decision, "parsing_error": None} if isinstance(result, dict) else decision

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        runnable = self.inner.with_structured_output(schema, **kwargs)
        if getattr(schema, "__name__", "") != "NextStep":
            return runnable
        return runnable | RunnableLambda(self._never_settle)

    def invoke(self, *args: Any, **kwargs: Any) -> Any:
        return self.inner.invoke(*args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)
