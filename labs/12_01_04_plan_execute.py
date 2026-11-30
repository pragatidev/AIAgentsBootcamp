# %%
"""Lab 24.10: plan, act and replan on a DataFlow billing ticket.

What we build: a planner that writes its plan before any tool runs, an executor that runs only the tools the
plan names, and a replanner that gets one more try when a step misses. plan, execute and the Plan schema are
the package's from dataflow/graphs/plan_execute.py: a step can only name a tool from the desk's list, and
execute turns anything else, or an order lookup the ticket needed and the plan left out, into a blocked row. You
type the replanner's message (the ticket, the plan that ran, what missed) and after_execute, the edge that sends
a run with a miss back to replan while the replan count is under the cap, and to stop otherwise.

What you learn: plan and execute is the pattern for work whose steps you can list before you start, and the
replan is what makes it survive a step that comes back wrong. The plan is data you can read before anything
runs, so a person or a test can check it. The cap on replans is what keeps the loop a workflow: without it, a
miss that no plan can fix plans forever, the way an agent with no recursion limit runs forever.

What will be true on your screen (lecture 24.10): the model line and the versions, then T-3005, a duplicate
charge on DF-1010, an order that exists: each plan with its steps and reasons, each trace, the replan count, why
it stopped, its path and seconds. Then the same ticket about DF-9999, an order that does not exist: the plan,
the lookup that finds nothing, one replan, a miss again (no plan can find an order that is not there), and the
stop with the reason. Last the bill. With the break, the DF-9999 run replans until the recursion limit of 10
stops it with GraphRecursionError.
"""

from importlib.metadata import version
from pathlib import Path
import json
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

import config
from dataflow.graphs.plan_execute import Plan, _plan_payload, execute, plan
from dataflow.patterns.meter import bill_line, run_metered, total_bill
from dataflow.patterns.plan_replan import MAX_REPLANS, REPLAN_SYSTEM, PlanReplanState, misses_of, stop

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))

RECURSION_LIMIT = 10


# %%
# TYPE THIS: replan_message and after_execute. The signatures and docstrings are given; you type the rest.
# The package's finished version is replan_message and after_execute in dataflow/patterns/plan_replan.py
# (lines 57 to 72).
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


# BREAK: in after_execute, delete the replan cap, so the if line reads if misses_of(state.get("trace")): and run.
# T-3005 still stops, because nothing missed. The DF-9999 ticket plans the lookup, misses, replans, misses again,
# and keeps going until the recursion limit stops it: GraphRecursionError: Recursion limit of 10 reached without
# hitting a stop condition. A replan without a cap is a runaway with extra steps. Put it back and run.

# %%
# Given, and walked line by line: the replan node and the builder. The replan node is one structured call with
# your message; its plan goes back through the same execute. The edges are build_plan_replan's in the package
# (dataflow/patterns/plan_replan.py, lines 107 to 115).
def replan_node(state: PlanReplanState) -> dict:
    decision = chat.with_structured_output(Plan).invoke(replan_message(state))
    return {"plan": _plan_payload(decision), "replans": state.get("replans", 0) + 1}


def build_plan_replan_desk():
    builder = StateGraph(PlanReplanState)
    builder.add_node("plan", lambda state: plan(state, model=chat))
    builder.add_node("execute", lambda state: execute(state))
    builder.add_node("replan", replan_node)
    builder.add_node("stop", stop)
    builder.add_edge(START, "plan")
    builder.add_edge("plan", "execute")
    builder.add_conditional_edges("execute", after_execute, ["replan", "stop"])
    builder.add_edge("replan", "execute")
    builder.add_edge("stop", END)
    return builder.compile(checkpointer=InMemorySaver())


# %%
rows = [json.loads(line) for line in (root / "dataflow" / "data" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()]
T3005 = next(row["text"] for row in rows if row["ticket_id"] == "T-3005")
RUNS = [("T-3005", T3005), ("DF-9999", T3005.replace("DF-1010", "DF-9999"))]

graph = build_plan_replan_desk()
bills = []
for label, ticket in RUNS:
    thread = {"configurable": {"thread_id": "lab-24-10-" + label}, "recursion_limit": RECURSION_LIMIT}
    print("ticket", label, ticket)
    bill = run_metered(graph, {"ticket": ticket}, thread)
    bills.append(bill)
    for snap in reversed(list(graph.get_state_history(thread))):
        if snap.next == ("execute",):
            print("plan" if not snap.values.get("replans") else "replan " + str(snap.values["replans"]))
            for step in snap.values["plan"]["steps"]:
                print("  step", step["tool"], "|", step["why"])
        if snap.next in (("replan",), ("stop",)):
            print("trace")
            for row in snap.values["trace"]:
                print("  ", row)
            print("misses", len(misses_of(snap.values["trace"])), "-> next", snap.next[0])
    state = bill["state"]
    print("replans", state.get("replans", 0), "| stop", state["stop_reason"])
    print("path", " > ".join(bill["path"]), "| seconds", bill["seconds"])

# %%
print(bill_line(total_bill(bills)))
