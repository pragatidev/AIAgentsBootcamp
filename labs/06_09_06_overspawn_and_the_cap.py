# %%
"""Lab 25.9: one agent against a team on the same ticket, tokens side by side.

What we build: our own number for what a team costs. T-3005, a duplicate charge on DF-1010, goes through two
desks that end at the same gate: the v7 team (a lead, two specialists and the writer, build_v7_supervisor) and
one agent with the same tools (build_single_desk: lookup_order, search_policy and issue_refund, the refund parked
for a person by HumanInTheLoopMiddleware). You type compare, which runs both under the meter from Lab 24.3, to the
refund park and through it with approve, and returns one row per desk. Then a team whose lead never settles, a
stand-in from the course's test fixtures, named and labelled, under the handoff cap of 4.

What you learn: a team is not "three times one agent". Every hop is another model call, and every call re-reads
the ticket and the notes so far, so the bill grows with the hops, not with the number of agents. Each call can
also be smaller: specialists that are fixed steps with short prompts may read fewer tokens than one agent that
carries every tool and the whole conversation on every lap, so read the table's columns one by one. The sources'
range for the same task is 3 to 10 times; the screen gives this desk's number on this model. A team is worth that
only for the three reasons in 25.1: context that would pollute one agent, work that can run in parallel, or
specialists that choose better. And a lead that never settles is the costly failure: the cap on handoffs is what
stops it, and without the cap only the recursion limit is left, after the bill has climbed.

What will be true on your screen (lecture 25.9): the model line and the versions, one table with a row for the
team and a row for the one agent (calls, tokens in, tokens out, seconds, whether it parked, the refund rows it
wrote, the reply), the ratios team over one agent, then the stand-in lead under the cap: each handoff with where
it went and the team's running usage_tokens, the stop reason, and last the bill for every real call. With the
break, the stand-in team runs until GraphRecursionError: Recursion limit of 12 reached without hitting a stop
condition, after printing the climb and what the run cost before it stopped. The ratio depends on the model and
the prompts; the first line says which model ran.
"""

from importlib.metadata import version
from pathlib import Path
import json
import sys
import time

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langgraph.errors import GraphRecursionError
from langgraph.types import Command

import config
from dataflow.graphs.single_desk import approve_all, build_single_desk
from dataflow.graphs.v7_supervisor import MAX_HANDOFFS, build_v7_supervisor
from dataflow.patterns.meter import CallCounter, bill_line, run_metered, total_bill
from dataflow.tools.refund import get_refunds_path, read_refunds
from tests.fixtures.arch_r2 import UndecidedLead

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))

RECURSION_LIMIT = 12


# %%
# Given, and walked: the two desks, each with how to start it and how a person approves its park. The team takes
# the ticket and resumes with "approve"; the one agent takes a message and resumes with one approve decision per
# parked call (approve_all in dataflow/graphs/single_desk.py).
def reply_of(state: dict) -> str:
    text = state.get("reply") or (state.get("messages") or [None])[-1].text
    return " ".join(str(text).split())


DESKS = [
    ("team", build_v7_supervisor(model=chat), lambda ticket: {"ticket": ticket}, lambda parked: "approve"),
    ("one agent", build_single_desk(model=chat), lambda ticket: {"messages": [{"role": "user", "content": ticket}]}, approve_all),
]


# %%
# TYPE THIS: compare. The signature and docstring are given; you type the rest. There is no package copy: this
# function is the lab's, and run_metered and total_bill are the meter you typed in Lab 24.3
# (dataflow/patterns/meter.py, lines 43 to 79).
def compare(ticket: str) -> list[dict]:
    """Run every desk on the same ticket under the meter, to the refund park and through it with approve.
    One row per desk: calls, tokens in and out, seconds, whether it parked, its refund rows, its reply."""
    rows = []
    for name, graph, inputs, approve in DESKS:
        thread = {"configurable": {"thread_id": "lab-25-9-" + name.replace(" ", "-")}, "recursion_limit": RECURSION_LIMIT}
        before = len(read_refunds())
        runs = [run_metered(graph, inputs(ticket), thread)]
        parked = graph.get_state(thread).interrupts
        if parked:
            runs.append(run_metered(graph, Command(resume=approve(parked[0].value)), thread))
        rows.append({
            "desk": name,
            **total_bill(runs),
            "parked": bool(parked),
            "refund_rows": len(read_refunds()) - before,
            "reply": reply_of(runs[-1]["state"]),
        })
    return rows


# BREAK: in the stand-in cell below, change max_handoffs=MAX_HANDOFFS to max_handoffs=None and run. The lead
# never settles and nothing counts it out: billing, policy, billing, policy, every hop another real call that
# re-reads the growing notes, until GraphRecursionError: Recursion limit of 12 reached without hitting a stop
# condition. The climb and what the run cost before it stopped print first. Put it back and run.

# %%
rows = [json.loads(line) for line in (root / "dataflow" / "data" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()]
T3005 = next(row["text"] for row in rows if row["ticket_id"] == "T-3005")
refunds_path = get_refunds_path()
if refunds_path.exists():
    refunds_path.unlink()
print("ticket T-3005", T3005)

table = compare(T3005)
print("desk\tcalls\ttokens_in\ttokens_out\tseconds\tparked\trefund_rows\treply")
for row in table:
    cells = [row[k] for k in ("desk", "calls", "tokens_in", "tokens_out", "seconds", "parked", "refund_rows")]
    print("\t".join(str(c) for c in cells) + "\t" + row["reply"][:160])
team, one = table


def times(a, b) -> str:
    return f"{a / b:.2f}x" if b else "n/a"


print("team over one agent | calls", times(team["calls"], one["calls"]), "| tokens_in", times(team["tokens_in"], one["tokens_in"]),
      "| tokens_out", times(team["tokens_out"], one["tokens_out"]), "| seconds", times(team["seconds"], one["seconds"]))
bills = [{k: row[k] for k in ("calls", "tokens_in", "tokens_out", "seconds")} for row in table]

# %%
# A lead that never settles: UndecidedLead, a stand-in from the course's test fixtures (tests/fixtures/arch_r2.py),
# labelled. The real model answers every call, so every token below is real; only the lead's next step is
# overridden after each call: billing, policy, billing, policy. The cap of 4 handoffs is what stops it.
print("a team whose lead never settles (tests/fixtures/arch_r2.py, UndecidedLead), cap", MAX_HANDOFFS)
undecided = build_v7_supervisor(model=UndecidedLead(chat), max_handoffs=MAX_HANDOFFS)
loop_thread = {"configurable": {"thread_id": "lab-25-9-undecided"}, "recursion_limit": RECURSION_LIMIT}
counter, started = CallCounter(), time.perf_counter()
try:
    bills.append(run_metered(undecided, {"ticket": T3005}, {**loop_thread, "callbacks": [counter]}))
except GraphRecursionError:
    so_far = {"calls": counter.calls, "tokens_in": counter.tokens_in, "tokens_out": counter.tokens_out,
              "seconds": round(time.perf_counter() - started, 1)}
    print("stopped by the recursion limit; what it cost before it stopped:", bill_line(so_far))
    raise
finally:
    for snap in reversed(list(undecided.get_state_history(loop_thread))):
        if snap.metadata.get("source") == "loop" and snap.values.get("next_step") and snap.next and snap.next[0] == snap.values["next_step"]:
            print("  handoff", snap.values.get("handoffs"), "->", snap.values["next_step"], "| usage_tokens", snap.values.get("usage_tokens"))
    last = undecided.get_state(loop_thread)
    print("stop_reason", last.values.get("stop_reason"), "| next", last.next)

# %%
print(bill_line(total_bill(bills)))
