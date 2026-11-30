# %%
"""Lab 25.5: build a supervisor with two specialists.

What we build: the DataFlow desk team, the course's own supervisor graph. A lead, supervise, reads the ticket and
the notes and answers with a typed NextStep: billing, policy, writer or escalate, with a why. Two specialists are
subgraphs with fixed steps: billing looks up the order and writes a finding, policy finds the paragraph. The writer
is the only node that may park a refund for a person and write the reply. You type route, which turns the lead's
NextStep into a handoff, a Command with the next node and the update, counting handoffs and stopping at the cap,
and the line that adds the lead to the graph with its four roads. The rest is the package's
(dataflow/graphs/v7_supervisor.py): NextStep, the specialists, the writer and its gate, walked line by line.

What you learn: a supervisor is a lead that decides, turn after turn, who runs next, and owns the conversation.
Command(goto=..., update=...) makes the lead's answer the next node and a state update in one return, and the
destinations on add_node put those roads on the drawing. The handoff count is what lets a cap stop a lead that
never settles: without it, only the recursion limit is left. The writer is the one gated place where money moves.

What will be true on your screen (lecture 25.5): the model line and the versions, then T-3005, a duplicate charge
on DF-1010: the path the team took (supervise, billing, supervise), the notes, the handoff count with the writer
next, the writer's parked payload asking a person to approve the refund (a node that parks has written nothing
yet, so the path stops before it), the resume with approve, the reply, one refund row, and the team's own token
count. Then a stand-in lead that never settles, from the course's test fixtures, under
the cap of 4: it is sent to the writer at the cap, with the stop reason. Last the bill for the real runs. With
the break, T-3005 still parks, and the stand-in lead runs until GraphRecursionError: Recursion limit of 12 reached
without hitting a stop condition.
"""

from importlib.metadata import version
from pathlib import Path
import json
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

import config
from dataflow.graphs.v1_triage import DeskContext
from dataflow.graphs.v7_supervisor import (
    MAX_HANDOFFS,
    SUPERVISE_SYSTEM,
    NextStep,
    TeamState,
    add_usage,
    build_billing_spec,
    build_policy_spec,
    escalate_node,
    writer,
)
from dataflow.patterns.meter import bill_line, run_metered, total_bill
from dataflow.tools.refund import get_refunds_path, read_refunds
from tests.fixtures.arch_r2 import FINDING_1010, REPLY_1010, RoleChat, never_settles

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))

RECURSION_LIMIT = 12


# %%
# TYPE THIS: route, and the line in build_team that adds the lead with its four roads (marked # you type this).
# The signatures, the docstrings and build_team's other lines are given; you type the rest. The package's finished
# version is the routing half of run_supervise (lines 329 to 351) and the add_node call in build_v7_supervisor
# (lines 660 to 664), both in dataflow/graphs/v7_supervisor.py.
def route(decision: NextStep | None, state: TeamState, max_handoffs: int | None) -> Command:
    """Turn the lead's NextStep into a handoff: the next node and the update, counting handoffs. At the cap,
    anything but the writer or escalate goes to the writer, with a stop reason."""
    n = int(state.get("handoffs") or 0)
    step = decision.step if decision is not None else "escalate"
    why = decision.why if decision is not None else ""
    update = {"next_step": step, "handoffs": n + 1}
    if max_handoffs is not None and n >= max_handoffs and step not in ("writer", "escalate"):
        step = "writer"
        update["next_step"] = step
        update["stop_reason"] = "handoff cap " + str(max_handoffs) + " reached"
    if step == "escalate" and why:
        update["notes"] = [{"source": "supervise", "why": why}]
    return Command(goto=step, update=update)


def build_team(lead, model):
    """The team's graph: the lead with its four roads, two specialist subgraphs, the writer and escalate."""
    builder = StateGraph(TeamState, context_schema=DeskContext)
    builder.add_node("supervise", lead, destinations=("billing", "policy", "writer", "escalate"))  # you type this
    builder.add_node("billing", build_billing_spec(model=model))
    builder.add_node("policy", build_policy_spec(model=model))
    builder.add_node("writer", lambda state: writer(state, model=model))
    builder.add_node("escalate", escalate_node)
    builder.add_edge(START, "supervise")
    builder.add_edge("billing", "supervise")
    builder.add_edge("policy", "supervise")
    builder.add_edge("writer", END)
    builder.add_edge("escalate", END)
    return builder.compile(checkpointer=InMemorySaver())


# BREAK: in route, change the update line to update = {"next_step": step} (the handoff count dropped) and run.
# T-3005 still parks at the writer: the happy path never needed the count. The stand-in lead that never settles is
# another story: handoffs stays at zero, so the cap can never fire, and the run stops only at the recursion limit:
# GraphRecursionError: Recursion limit of 12 reached without hitting a stop condition. Put it back and run.

# %%
# Given, and walked line by line: the lead node. One structured call that returns a NextStep (include_raw keeps
# the call's usage), your route, and add_usage, which adds the call's tokens to the team's own count. It is
# run_supervise in the package (lines 289 to 351) without the check on a finding's order id, which is Lab 25.6's.
def make_lead(model, max_handoffs=MAX_HANDOFFS):
    def supervise(state: TeamState) -> Command:
        asked = "Ticket:\n" + str(state.get("ticket") or "") + "\n\nNotes so far:\n" + str(state.get("notes") or [])
        result = model.with_structured_output(NextStep, include_raw=True).invoke(
            [{"role": "system", "content": SUPERVISE_SYSTEM}, {"role": "user", "content": asked}]
        )
        command = route(result.get("parsed"), state, max_handoffs)
        command.update["_usage_node"] = "supervise"
        add_usage(command.update, result)
        return command

    return supervise


# %%
rows = [json.loads(line) for line in (root / "dataflow" / "data" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()]
T3005 = next(row["text"] for row in rows if row["ticket_id"] == "T-3005")
refunds_path = get_refunds_path()
if refunds_path.exists():
    refunds_path.unlink()

print("ticket T-3005", T3005)
team = build_team(make_lead(chat), chat)
thread = {"configurable": {"thread_id": "lab-25-5"}, "recursion_limit": RECURSION_LIMIT}
parked = run_metered(team, {"ticket": T3005}, thread)
print("path", " > ".join(parked["path"]))
state = team.get_state(thread)
for note in state.values.get("notes") or []:
    print("note", note)
print("handoffs", state.values.get("handoffs"), "| next", state.next)
bills = [parked]
if state.interrupts:
    print("parked at the writer, payload", state.interrupts[0].value)
    done = run_metered(team, Command(resume="approve"), thread)
    bills.append(done)
    print("resumed with approve, path", " > ".join(done["path"]))
else:
    print("did not park")
final = team.get_state(thread).values
print("reply", " ".join(str(final.get("reply") or "").split()))
print("refund", final.get("refund"))
print("refund rows", len(read_refunds()))
print("usage_tokens", final.get("usage_tokens"), "(the team's own count: tokens in plus out, added by add_usage)")
print("usage_log", final.get("usage_log"))

# %%
# A lead that never settles: a stand-in from the course's test fixtures (tests/fixtures/arch_r2.py). Its model is
# scripted, so it never calls a real model: the lead answers billing, policy, billing, policy, and the billing
# finding and the reply are fixed. Its calls are not in the bill. The cap of 4 is what stops it.
stand_in = RoleChat(replies=[REPLY_1010], structured={"NextStep": never_settles(), "BillingFinding": FINDING_1010})
looping = build_team(make_lead(stand_in, max_handoffs=MAX_HANDOFFS), stand_in)
loop_thread = {"configurable": {"thread_id": "lab-25-5-stand-in"}, "recursion_limit": RECURSION_LIMIT}
print("a lead that never settles, cap", MAX_HANDOFFS)
for update in looping.stream({"ticket": T3005}, loop_thread, stream_mode="updates"):
    for node, change in update.items():
        if node == "supervise":
            print("  supervise -> handoff", change.get("handoffs"), "next", change["next_step"])
loop_state = looping.get_state(loop_thread)
print("stop_reason", loop_state.values.get("stop_reason"), "| handoffs", loop_state.values.get("handoffs"), "| next", loop_state.next)

# %%
print(bill_line(total_bill(bills)))
