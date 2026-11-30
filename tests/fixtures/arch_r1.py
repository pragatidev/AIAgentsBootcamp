"""Scripted models and fixture texts for the Section 24 lab tests (ARCH-R1), and the drafts Lab 24.12 reads.

ScriptedChat is a real BaseChatModel, so a run's callbacks see every call it makes, structured-output calls
included, the way they see a provider's calls. Every call it answers carries the same usage_metadata (USAGE),
so a test knows a run's bill before the run: calls times 100 tokens in and 10 tokens out.

replies are played in order for plain calls (the last one repeats); an AIMessage with tool_calls plays as a
tool request. structured maps a schema's class name to a dict, a list of dicts played in order (the last one
repeats), or a function of the messages that returns a dict. A string in place of a dict is sent back as the
reply's text unchanged, so a test can hand the parser an answer it cannot read.
"""

from __future__ import annotations

import json
import threading
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from pydantic import Field, PrivateAttr

USAGE = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110}


def text_of(messages: Any) -> str:
    """Every message's text, joined, so a scripted answer can depend on what was asked."""
    parts = []
    for message in messages or []:
        if isinstance(message, BaseMessage):
            parts.append(str(message.content))
        elif isinstance(message, dict):
            parts.append(str(message.get("content", "")))
        else:
            parts.append(str(message))
    return "\n".join(parts)


class ScriptedChat(BaseChatModel):
    """A chat model that plays a script and reports fixed usage on every call."""

    replies: list[Any] = Field(default_factory=lambda: ["ok"])
    structured: dict[str, Any] = Field(default_factory=dict)
    usage: dict[str, int] = Field(default_factory=lambda: dict(USAGE))
    calls: int = 0
    asked: list[str] = Field(default_factory=list)
    _reply_i: int = PrivateAttr(default=0)
    _schema_i: dict[str, int] = PrivateAttr(default_factory=dict)
    _lock: Any = PrivateAttr(default_factory=threading.Lock)

    @property
    def _llm_type(self) -> str:
        return "scripted-chat"

    def bind_tools(self, tools: Any, **kwargs: Any) -> ScriptedChat:
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        name = schema.__name__
        return self.bind(schema_name=name) | RunnableLambda(lambda message: schema.model_validate_json(message.content))

    def _payload(self, name: str, messages: Any) -> dict[str, Any] | str:
        if name not in self.structured:
            raise KeyError(f"ScriptedChat has no structured answer for {name}")
        raw = self.structured[name]
        if callable(raw):
            raw = raw(messages)
        elif isinstance(raw, list):
            i = self._schema_i.get(name, 0)
            self._schema_i[name] = i + 1
            raw = raw[min(i, len(raw) - 1)]
        return raw if isinstance(raw, str) else dict(raw)

    def _generate(self, messages: list[Any], stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        name = str(kwargs.get("schema_name") or "")
        with self._lock:
            self.calls += 1
            self.asked.append(name or "reply")
            tool_calls: list[dict[str, Any]] = []
            if name:
                payload = self._payload(name, messages)
                content = payload if isinstance(payload, str) else json.dumps(payload)
            else:
                item = self.replies[min(self._reply_i, len(self.replies) - 1)]
                self._reply_i += 1
                if isinstance(item, AIMessage):
                    content = str(item.content)
                    tool_calls = [{**call, "id": f"call_{self.calls}"} for call in item.tool_calls]
                else:
                    content = str(item)
            message = AIMessage(content=content, tool_calls=tool_calls, usage_metadata=dict(self.usage))
        return ChatResult(generations=[ChatGeneration(message=message)])


def tool_request(name: str, **args: Any) -> AIMessage:
    """One scripted tool request, for an agent lap."""
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "call_0", "type": "tool_call"}])


# Lab 24.3: a route for each ticket, and an agent that asks for one tool, then answers.
ROUTES = {"T-3002": "orders", "T-3003": "policy", "T-3005": "orders"}


def route_by_ticket(messages: Any) -> dict[str, str]:
    """The classifier's answer for the three lab tickets, read from their text."""
    text = text_of(messages)
    if "DF-1002" in text or "DF-1010" in text:
        return {"route": "orders"}
    return {"route": "policy"}


# Lab 24.7: replies and the three reviewers' votes.
RISKY_REPLY = "Order DF-1010 was billed twice. We will refund the extra 22.0 to your card today."
NO_ID_REPLY = "We are sorry about the double charge. We will refund the extra amount today."
POLICY_REPLY = "Our return window is 30 days from delivery, for unused items."


def votes(money: bool, order: bool, policy: bool) -> Any:
    """A Vote answer for each reviewer, chosen by the reviewer's name in its system message."""

    def answer(messages: Any) -> dict[str, Any]:
        text = text_of(messages)
        for name, flag in (("money", money), ("order", order), ("policy", policy)):
            if f"the {name} reviewer" in text:
                return {"flag": flag, "why": f"scripted {name} vote"}
        raise KeyError("no reviewer name in the messages")

    return answer


# Lab 24.10: plans.
LOOKUP_PLAN = {"steps": [{"tool": "lookup_order_by_id", "why": "read the order row"}]}

# Lab 24.12: three drafts for Sarah Chen, each missing one fact the code checks.
DRAFT_NO_NAME = (
    "Hi there, your Python work stood out, and it fits the Software Engineer role at TechFlow Solutions. "
    "Could we set up a short call this week?"
)
DRAFT_NO_SKILL = (
    "Hi Sarah Chen, your background stood out, and it fits the Software Engineer role at TechFlow Solutions. "
    "Could we set up a short call this week?"
)
DRAFT_NO_ROLE = (
    "Hi Sarah Chen, your Python work stood out on your resume. "
    "Could we set up a short call this week?"
)
# (the fact left out, how the code's miss for it starts, the draft)
CRITIC_DRAFTS = [
    ("the name", "candidate name", DRAFT_NO_NAME),
    ("the skill", "skill", DRAFT_NO_SKILL),
    ("the role title", "role title", DRAFT_NO_ROLE),
]
RUBBER_STAMP = {"Misses": {"items": []}}
REVISED = (
    "Hi Sarah Chen, your Python work stood out, and it fits the Software Engineer role at TechFlow Solutions. "
    "Could we set up a short call this week?"
)

# Lab 24.14: the judge's three scores.
JUDGED_LOW = {"names_the_candidate": 0.2, "names_the_role": 0.2, "cites_one_resume_skill": 0.2}
JUDGED_HIGH = {"names_the_candidate": 1.0, "names_the_role": 1.0, "cites_one_resume_skill": 1.0}
SHORT_DRAFT = REVISED
LONG_DRAFT = " ".join(["word"] * 200)
