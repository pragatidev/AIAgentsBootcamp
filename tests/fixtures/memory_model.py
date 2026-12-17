"""A scripted customer-desk model for the memory desk tests. Not a live model.

It answers by what the turn asks: "email me" gets one save_contact_preference call, "where is" plus an
order id gets one call to the lookup tool the desk bound (lookup_my_order on the memory desk), "first
thing I asked" is answered from the thread, and anything else gets a short sentence. It records the instructions every call was sent, in systems.
write_for, when set, adds a customer_id argument to the save call: the model naming whose drawer to
write, which only a broken tool would listen to.
"""

from __future__ import annotations

import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field


class MemoryCustomer(BaseChatModel):
    calls: int = 0
    systems: list = Field(default_factory=list)
    write_for: str | None = None
    lookup: str = "lookup_order"

    @property
    def _llm_type(self) -> str:
        return "memory-customer-script"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "MemoryCustomer":
        names = [str(getattr(t, "name", "")) for t in tools]
        self.lookup = next((n for n in names if n.startswith("lookup")), self.lookup)
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls += 1
        self.systems.append(next((str(m.content) for m in messages if isinstance(m, SystemMessage)), ""))
        start = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
        human = str(messages[start].content)
        low = human.lower()
        called = [c["name"] for m in messages[start + 1 :] if isinstance(m, AIMessage) for c in (m.tool_calls or [])]
        order = re.search(r"DF-\d+", human)
        if "email me" in low and "save_contact_preference" not in called:
            args: dict = {"channel": "email"}
            if self.write_for:
                args["customer_id"] = self.write_for
            return self._call("save_contact_preference", args)
        if order and "where is" in low and self.lookup not in called:
            return self._call(self.lookup, {"order_id": order.group(0)})
        if "first thing i asked" in low:
            first = next(str(m.content) for m in messages if isinstance(m, HumanMessage))
            return self._say("The first thing you asked was: " + first)
        if isinstance(messages[-1], ToolMessage):
            return self._say("Done. " + str(messages[-1].content)[:80])
        return self._say("Happy to help with that.")

    def _call(self, name: str, args: dict) -> ChatResult:
        call = {"name": name, "args": args, "id": f"{name[:4]}{self.calls}", "type": "tool_call"}
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=[call]))])

    @staticmethod
    def _say(text: str) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])
