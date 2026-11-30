"""A scripted model whose replies carry content as a list of content blocks (ARCH-R5).

On Ollama a reply's .content is a string. On langchain-google-genai 4.4.0 it is a list of content blocks,
[{"type": "text", "text": "..."}], and the hosted captures (LAB_FIX_RESULT.md, HOSTED CAPTURES, points 1 and 2)
show what that does to a lab that reads .content as text: Lab 25.3 stops with AttributeError: 'list' object has
no attribute 'split', and Lab 25.9's one-agent reply prints as a raw list. BlockChat is R2's RoleChat with that one
difference, so any Part 7 lab can be run on it offline: every plain reply's text comes back as one text block, a
reply with only tool calls comes back with an empty list, and the tool calls are unchanged. A structured call
parses the reply's text, the way a provider's own parser reads its blocks. Every call is still 100 tokens in and
10 out (R1's USAGE).
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda

from tests.fixtures.arch_r2 import RoleChat

__all__ = ["BlockChat", "blocks", "like"]


def blocks(text: str) -> list[dict[str, str]]:
    """One reply's text as the content blocks langchain-google-genai 4.4.0 returns: one text block, or none."""
    return [{"type": "text", "text": text}] if text else []


class BlockChat(RoleChat):
    """RoleChat whose replies carry their text as a list of content blocks, never a string."""

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        def parse(message: Any) -> Any:
            return schema.model_validate_json(message.text)

        def with_raw(message: Any) -> dict:
            try:
                return {"raw": message, "parsed": parse(message), "parsing_error": None}
            except Exception as exc:  # a provider hands back the error beside the raw message, not raised
                return {"raw": message, "parsed": None, "parsing_error": exc}

        return self.bind(schema_name=schema.__name__) | RunnableLambda(with_raw if kwargs.get("include_raw") else parse)

    def _generate(self, messages: list[Any], stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        result = super()._generate(messages, stop, run_manager, **kwargs)
        message = result.generations[0].message
        listed = AIMessage(
            content=blocks(str(message.content)),
            tool_calls=message.tool_calls,
            usage_metadata=message.usage_metadata,
        )
        return ChatResult(generations=[ChatGeneration(message=listed)])


def like(model: Any) -> BlockChat:
    """A BlockChat that plays the same script as a lab test's ScriptedChat or RoleChat."""
    return BlockChat(
        replies=list(model.replies),
        structured=dict(model.structured),
        usage=dict(model.usage),
        by_role=getattr(model, "by_role", None),
    )
