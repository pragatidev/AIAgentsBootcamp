"""A scripted chat model for the screen's tests: it streams, so LangGraph's messages lane sees its tokens.

FakeChatModel is duck-typed and never fires the callbacks the messages lane listens to.
This one is a real BaseChatModel. Structured calls (the RAG route, the grade, the refund
desk's route) stream their JSON, as a local model's do; free text streams the answer.
"""

from __future__ import annotations

import json
from typing import Any, Iterator

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import RunnableLambda

POLICY_PASSAGE = {
    "text": "The customer return window is 30 days from delivery. Returns are allowed within 30 days of delivery when the item is unused.",
    "source": "dataflow/wiki/return_policy.md",
    "folder": "wiki",
}
ANSWER = "Our return window is 30 days from delivery, for unused items."
GRADE_JSON = {"label": "keep", "reason": "The passage directly answers the return window."}


class ScreenModel(BaseChatModel):
    answer: str = ANSWER
    rag_route: str = "retrieve"
    desk_route: str = "refund"

    @property
    def _llm_type(self) -> str:
        return "screen-scripted"

    def _text(self, schema: str) -> str:
        if schema == "Route":
            return json.dumps({"route": self.rag_route})
        if schema == "HitlDecision":
            return json.dumps({"route": self.desk_route})
        if schema == "Grade":
            return json.dumps(GRADE_JSON)
        return self.answer

    def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, schema: str = "", **kwargs: Any) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self._text(schema)))])

    def _stream(self, messages: Any, stop: Any = None, run_manager: Any = None, schema: str = "", **kwargs: Any) -> Iterator[ChatGenerationChunk]:
        text = self._text(schema)
        for i in range(0, len(text), 6):
            yield ChatGenerationChunk(message=AIMessageChunk(content=text[i : i + 6]))

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        return self.bind(schema=schema.__name__) | RunnableLambda(lambda message: schema.model_validate_json(message.content))
