"""DataFlow v7, the orchestrator: a lead agent that calls a worker agent as a tool (Lab 25.3).

This is the subagents pattern from the LangChain docs: the worker is a whole agent (create_agent with the
retrieve tool over the Section 8 index), and the lead is another agent whose only tool, research_policy, runs
the worker on one sub-question and returns only the worker's last message. The lead decides, turn by turn, how
many times to call it and with what. The worker's messages stay inside the tool call and never enter the
lead's state: the lead sees one tool message per call, a few sentences long.

WorkerRuns is the meter's helper for this shape: a callback handler attached to the worker that keeps one row
per worker run (its calls, tokens in and out, and when it started and ended), so a lab can print each worker's
bill beside the lead's.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from langchain.agents import create_agent
from langchain.tools import tool
from langchain_core.callbacks import BaseCallbackHandler

from config import get_chat_model
from dataflow.tools.retrieve import retrieve

__all__ = [
    "LEAD_SYSTEM",
    "WORKER_SYSTEM",
    "WorkerRuns",
    "build_policy_lead",
    "build_worker",
    "make_research_policy",
    "workers_bill",
]

WORKER_SYSTEM = (
    "You are a DataFlow policy researcher. You get one question. Call retrieve to read the DataFlow "
    "policies, then answer in two or three sentences, naming the source file of each fact. If the passages "
    "do not answer the question, say plainly that the policies do not say."
)

LEAD_SYSTEM = (
    "You are the DataFlow support lead. A support person asks you about our policies. You do not read the "
    "policies yourself: research_policy does, one focused question at a time. Call it once for each part "
    "of the question that needs its own answer. Then answer the support person in a short paragraph built "
    "only from what research_policy returned, and say which parts the policies do not cover."
)


def build_worker(model: Any = None):
    """The worker: an agent with the retrieve tool and its own short prompt."""
    return create_agent(model or get_chat_model(), tools=[retrieve], system_prompt=WORKER_SYSTEM, name="worker")


def make_research_policy(worker):
    """The worker wrapped as a tool: Lab 25.3 types the tool inside."""

    @tool
    def research_policy(question: str) -> str:
        """Ask the policy researcher one focused question about DataFlow's customer policies (returns,
        refunds, payments, shipping). It reads the policy pages itself and answers in a few sentences with
        the source file. Call it once for each part of a question."""
        messages = [{"role": "user", "content": question}]
        result = worker.invoke({"messages": messages})
        return result["messages"][-1].text

    return research_policy


def build_policy_lead(model: Any = None, worker_model: Any = None, worker_callbacks: list | None = None):
    """The lead: an agent whose only tool is the worker. worker_model defaults to the lead's model."""
    chat = model or get_chat_model()
    worker = build_worker(worker_model or chat)
    if worker_callbacks:
        worker = worker.with_config(callbacks=list(worker_callbacks))
    research_policy = make_research_policy(worker)
    lead = create_agent(
        chat,
        tools=[research_policy],
        system_prompt=LEAD_SYSTEM,
        name="lead",
    )
    return lead


class WorkerRuns(BaseCallbackHandler):
    """One row per worker run: calls, tokens in and out, start and end. Attach it to the worker.

    A worker run is a chain the handler meets with no parent it already knows; every run and model call
    under it belongs to that row, even when the lead runs several workers side by side.
    """

    def __init__(self) -> None:
        self.runs: list[dict] = []
        self._row: dict[Any, int] = {}
        self._lock = threading.Lock()

    def on_chain_start(self, serialized: Any, inputs: Any, *, run_id: Any, parent_run_id: Any = None, **kwargs: Any) -> None:
        with self._lock:
            if parent_run_id in self._row:
                self._row[run_id] = self._row[parent_run_id]
                return
            self._row[run_id] = len(self.runs)
            asked = (inputs or {}).get("messages") if isinstance(inputs, dict) else None
            question = asked[-1].get("content") if asked and isinstance(asked[-1], dict) else getattr((asked or [None])[-1], "content", "")
            self.runs.append(
                {"question": str(question or ""), "calls": 0, "tokens_in": 0, "tokens_out": 0,
                 "start": time.perf_counter(), "end": None, "root": run_id}
            )

    def _end(self, run_id: Any) -> None:
        with self._lock:
            row = self._row.get(run_id)
            if row is not None and self.runs[row]["root"] == run_id:
                self.runs[row]["end"] = time.perf_counter()

    def on_chain_end(self, outputs: Any, *, run_id: Any, **kwargs: Any) -> None:
        self._end(run_id)

    def on_chain_error(self, error: BaseException, *, run_id: Any, **kwargs: Any) -> None:
        self._end(run_id)

    def on_chat_model_start(self, serialized: Any, messages: Any, *, run_id: Any, parent_run_id: Any = None, **kwargs: Any) -> None:
        with self._lock:
            self._row[run_id] = self._row.get(parent_run_id)

    def on_llm_end(self, response: Any, *, run_id: Any, **kwargs: Any) -> None:
        with self._lock:
            row = self._row.get(run_id)
            if row is None:
                return
            run = self.runs[row]
            run["calls"] += 1
            for generations in response.generations:
                for generation in generations:
                    usage = getattr(getattr(generation, "message", None), "usage_metadata", None) or {}
                    run["tokens_in"] += int(usage.get("input_tokens") or 0)
                    run["tokens_out"] += int(usage.get("output_tokens") or 0)


def workers_bill(runs: list[dict]) -> dict:
    """Every worker run added into one bill. seconds is the wall time while at least one worker was running."""
    spans = sorted((r["start"], r["end"] if r["end"] is not None else r["start"]) for r in runs)
    busy, open_start, open_end = 0.0, None, None
    for start, end in spans:
        if open_end is None or start > open_end:
            busy += (open_end - open_start) if open_end is not None else 0.0
            open_start, open_end = start, end
        else:
            open_end = max(open_end, end)
    busy += (open_end - open_start) if open_end is not None else 0.0
    return {
        "calls": sum(r["calls"] for r in runs),
        "tokens_in": sum(r["tokens_in"] for r in runs),
        "tokens_out": sum(r["tokens_out"] for r in runs),
        "seconds": round(busy, 1),
    }
