"""The meter: what one graph run cost, read from the model's own usage reports, never estimated.

CallCounter is a callback handler. A graph run hands its callbacks to every node, and every model call made
inside a node reports to them when it ends, structured-output calls included, so the counter sees calls that
never leave a message in the state. run_metered runs a graph once under a fresh counter and returns the node
path, the final state, the calls, the input and output tokens and the seconds. bill_line is the last line every
Part 7 lab prints. last_message_bill is the wrong way to read a bill, kept for Lab 24.3's break: it reads only
the final state's last AI message.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage
from langchain_core.outputs import LLMResult

__all__ = ["CallCounter", "bill_line", "last_message_bill", "run_metered", "total_bill"]


class CallCounter(BaseCallbackHandler):
    """Counts every model call in a run and adds up the tokens each call reports."""

    def __init__(self) -> None:
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self._lock = threading.Lock()  # parallel nodes report from their own threads

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        with self._lock:
            self.calls += 1
            for generations in response.generations:
                for generation in generations:
                    usage = getattr(getattr(generation, "message", None), "usage_metadata", None) or {}
                    self.tokens_in += int(usage.get("input_tokens") or 0)
                    self.tokens_out += int(usage.get("output_tokens") or 0)


def run_metered(graph, inputs, config=None) -> dict:
    """Run the graph once. Return its path, final state, calls, tokens in and out, and seconds."""
    counter = CallCounter()
    run_config = {**(config or {}), "callbacks": [*(config or {}).get("callbacks", []), counter]}
    path, state = [], {}
    started = time.perf_counter()
    for mode, chunk in graph.stream(inputs, run_config, stream_mode=["updates", "values"]):
        if mode == "updates":
            path += [name for name in chunk if not name.startswith("__")]
        else:
            state = chunk
    seconds = round(time.perf_counter() - started, 1)
    bill = {"calls": counter.calls, "tokens_in": counter.tokens_in, "tokens_out": counter.tokens_out}
    return {"path": path, "state": state, **bill, "seconds": seconds}


def last_message_bill(state: dict) -> dict:
    """The wrong way to read a bill: the usage on the final state's last AI message, as if it were one call."""
    for message in reversed(list((state or {}).get("messages") or [])):
        if isinstance(message, AIMessage):
            usage = message.usage_metadata or {}
            return {
                "calls": 1,
                "tokens_in": int(usage.get("input_tokens") or 0),
                "tokens_out": int(usage.get("output_tokens") or 0),
            }
    return {"calls": 0, "tokens_in": 0, "tokens_out": 0}


def total_bill(bills: list[dict]) -> dict:
    """Add several runs' bills into one."""
    return {
        "calls": sum(b["calls"] for b in bills),
        "tokens_in": sum(b["tokens_in"] for b in bills),
        "tokens_out": sum(b["tokens_out"] for b in bills),
        "seconds": round(sum(b["seconds"] for b in bills), 1),
    }


def bill_line(bill: dict) -> str:
    """The meter's line, the last line every Part 7 lab prints."""
    return (
        f"bill calls={bill['calls']} tokens_in={bill['tokens_in']} "
        f"tokens_out={bill['tokens_out']} seconds={bill['seconds']}"
    )
