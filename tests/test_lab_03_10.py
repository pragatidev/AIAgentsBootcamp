"""Lab 03.10, cleared_in typed by the student, and what clearing does to the window and the thread.

A scripted model stands in for the real one here, and only here: it looks an order up when asked about
one, answers a status from its own earlier reply, and answers a price only from a tool result it can
still read, looking the order up again when that result was cleared.
"""

import re
import runpy
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

import config
from tests.fixtures.lab_copy import lab_copy

LAB = Path(__file__).resolve().parents[1] / "labs" / "03_10_clear_old_tool_results.py"


class OrderDesk(BaseChatModel):
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "order-desk-script"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "OrderDesk":
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls += 1
        last = messages[-1]
        if isinstance(last, ToolMessage):
            text = str(last.content)
            oid = re.search(r"DF-\d+", text).group(0)
            status = re.search(r"""status['"]?:\s*['"](\w+)""", text).group(1)
            amount = re.search(r"""amount['"]?:\s*([\d.]+)""", text).group(1)
            asked = str(next(m.content for m in reversed(messages) if isinstance(m, HumanMessage)))
            said = f"{oid} cost {amount} dollars." if "cost" in asked else f"Order {oid} is {status}."
            return self._say(said)
        question = str(last.content)
        oid = re.search(r"DF-\d+", question).group(0)
        if "status of" in question:
            earlier = next(str(m.content) for m in messages if isinstance(m, AIMessage) and oid in str(m.content))
            return self._say(earlier)
        if "cost" in question:
            readable = [m for m in messages if isinstance(m, ToolMessage) and oid in str(m.content)]
            if readable:
                amount = re.search(r"""amount['"]?:\s*([\d.]+)""", str(readable[0].content)).group(1)
                return self._say(f"{oid} cost {amount} dollars.")
        call = {"name": "lookup_order", "args": {"order_id": oid}, "id": f"c{self.calls}", "type": "tool_call"}
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=[call]))])

    @staticmethod
    def _say(text: str) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])


@pytest.fixture
def run_lab(monkeypatch, capsys):
    def run(path: Path = LAB):
        monkeypatch.setattr(config, "get_chat_model", lambda **kw: OrderDesk())
        lab = runpy.run_path(str(path), run_name="__main__")
        return lab, capsys.readouterr().out.splitlines()

    return run


def test_cleared_in_counts_only_the_placeholder(run_lab):
    lab, _ = run_lab()
    cleared_in = lab["cleared_in"]
    window = [
        HumanMessage(content="Where is DF-1001?"),
        ToolMessage(content="[cleared]", tool_call_id="a"),
        ToolMessage(content='{"status": "delivered"}', tool_call_id="b"),
        AIMessage(content="[cleared]"),
    ]
    assert cleared_in(window) == 1
    assert cleared_in([]) == 0


def test_clearing_trims_the_window_and_keeps_the_thread(run_lab):
    lab, out = run_lab()
    plain, cleared = lab["plain"], lab["cleared"]
    assert plain["cleared_results"] == 0 and cleared["cleared_results"] >= 1
    assert cleared["last_call_tokens"] < plain["last_call_tokens"]
    assert plain["thread_cleared_results"] == cleared["thread_cleared_results"] == 0
    # The status was in the desk's own reply, so clearing did not lose it; the price was only in a result.
    assert plain["price_question_called_lookup"] is False and plain["price_reply_has_price"] is True
    assert cleared["price_question_called_lookup"] is True and cleared["price_reply_has_price"] is True
    assert "window_smaller True" in out


def test_the_break_clears_nothing(run_lab, tmp_path):
    copy = lab_copy(LAB, tmp_path, "TRIGGER = 300", "TRIGGER = 100_000")
    lab, out = run_lab(copy)
    assert lab["cleared"]["cleared_results"] == 0
    assert lab["cleared"]["last_call_tokens"] == lab["plain"]["last_call_tokens"]
    assert "window_smaller False" in out
