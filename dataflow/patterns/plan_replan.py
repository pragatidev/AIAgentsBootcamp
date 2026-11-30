"""DataFlow plan, act and replan. plan, execute and Plan are dataflow/graphs/plan_execute.py's, unchanged; this
module adds a replan node, the router after execute, and a stop node that says why the run ended.

A miss is a trace row that was blocked (a tool the plan did not name, or the order lookup the ticket needed and
the plan left out) or a lookup that came back not found. after_execute sends a run with a miss to replan while
the replan count is under max_replans, and to stop otherwise. replan makes one structured call with the ticket,
the plan that ran and what missed, and its new plan runs through the same execute.
"""

from __future__ import annotations

import json
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from dataflow.envelope import DeskContext
from dataflow.graphs.plan_execute import PLAN_SYSTEM, Plan, PlanExecuteState, _plan_payload, _resolve_chat, execute, plan

__all__ = [
    "MAX_REPLANS",
    "PlanReplanState",
    "REPLAN_SYSTEM",
    "after_execute",
    "build_plan_replan",
    "misses_of",
    "replan",
    "replan_message",
    "stop",
]

MAX_REPLANS = 1

REPLAN_SYSTEM = (
    PLAN_SYSTEM
    + " You are replanning: the last plan ran and something missed. "
    "Write a new plan that fixes the miss. If no allowed tool can fix it, write the plan you would still run."
)


class PlanReplanState(PlanExecuteState, total=False):
    replans: int
    stop_reason: str


def misses_of(trace: list | None) -> list[dict]:
    """The rows of a trace that missed: blocked, or a lookup that found nothing."""
    rows = []
    for row in trace or []:
        result = row.get("result")
        if row.get("blocked") or (isinstance(result, dict) and result.get("found") is False):
            rows.append(row)
    return rows


def replan_message(state: PlanReplanState) -> list[dict]:
    """The replanner's messages: the ticket, the plan that ran, and what missed."""
    misses = misses_of(state.get("trace"))
    user = (
        "Ticket: " + state["ticket"]
        + "\n\nThe plan that ran: " + json.dumps(state["plan"])
        + "\n\nWhat missed: " + json.dumps(misses)
    )
    return [{"role": "system", "content": REPLAN_SYSTEM}, {"role": "user", "content": user}]


def after_execute(state: PlanReplanState, max_replans: int = MAX_REPLANS) -> str:
    """A run with a miss goes back to replan while the replan count is under the cap; otherwise it stops."""
    if misses_of(state.get("trace")) and state.get("replans", 0) < max_replans:
        return "replan"
    return "stop"


def replan(state, runtime=None, *, model=None):
    """One structured call: a new plan from the ticket, the old plan and the miss."""
    chat = _resolve_chat(runtime, model)
    decision = chat.with_structured_output(Plan).invoke(replan_message(state))
    return {"plan": _plan_payload(decision), "replans": state.get("replans", 0) + 1}


def stop(state: PlanReplanState) -> dict:
    """Write why the run ended: every step ran, or the first miss that was still there."""
    misses = misses_of(state.get("trace"))
    if not misses:
        return {"stop_reason": "done, every planned step ran"}
    first = misses[0]
    why = first.get("reason") or (first.get("result") or {}).get("reason") or "missed"
    return {"stop_reason": f"stopped after {state.get('replans', 0)} replan(s), {first['tool']}: {why}"}


def build_plan_replan(model=None, max_replans: int = MAX_REPLANS):
    builder = StateGraph(PlanReplanState, context_schema=DeskContext)

    def plan_node(state: PlanReplanState, runtime: Runtime[DeskContext] | None = None) -> dict[str, Any]:
        return plan(state, runtime=runtime, model=model)

    def execute_node(state: PlanReplanState) -> dict[str, Any]:
        return execute(state)

    def replan_node(state: PlanReplanState, runtime: Runtime[DeskContext] | None = None) -> dict[str, Any]:
        return replan(state, runtime=runtime, model=model)

    def route(state: PlanReplanState) -> str:
        return after_execute(state, max_replans)

    builder.add_node("plan", plan_node)
    builder.add_node("execute", execute_node)
    builder.add_node("replan", replan_node)
    builder.add_node("stop", stop)
    builder.add_edge(START, "plan")
    builder.add_edge("plan", "execute")
    builder.add_conditional_edges("execute", route, ["replan", "stop"])
    builder.add_edge("replan", "execute")
    builder.add_edge("stop", END)
    return builder.compile()
