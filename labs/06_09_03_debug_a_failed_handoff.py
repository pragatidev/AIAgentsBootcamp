# %%
"""Lab 25.6: a specialist hands back the wrong order, and the lead catches it.

What we build: the check that sits where a finding crosses from one agent to another. The DataFlow team from Lab
25.5 runs T-3005, a duplicate charge on DF-1010, twice. First with the real billing specialist. Then with a
stand-in from the course's test fixtures, named and labelled: a billing specialist that misreads the ticket and
returns a finding for DF-9999, an order the customer never named. You type check_finding, which reads the latest
finding and returns a rejected note when its order id is not in the ticket, and the two lines in the lead that
send a rejected run to a person instead of on to the writer.

What you learn: in a team, one agent's output is the next agent's input, and nothing in the handoff says the
finding is right. Verification is its own family of team failures, and the place to check is the seam where the
finding comes back, in code, before anything downstream trusts it. The lead's prompt also asks it to escalate a
finding whose order is not in the ticket; the prompt is a guide the model may follow, the check is a control.

What will be true on your screen (lecture 25.6): the model line and the versions; the real specialist's run: its
path, the DF-1010 finding, the writer parked with the refund on DF-1010, the resume with approve and one refund
row; then the stand-in's run: the DF-9999 finding, the rejected note, the path ending at escalate, the reply
"Escalated to a person: finding names DF-9999 which is not in the ticket", no interrupt and no new refund row;
last the bill. With the break, the stand-in's run goes on to the writer, which parks and asks a person to approve
a refund of 22.0 on order DF-9999: the person at the gate is now the only check. (On a real model the lead may
escalate on its own, because its prompt asks it to; the screen shows what it did.)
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
from tests.fixtures.arch_r2 import misreading_billing

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))

RECURSION_LIMIT = 12


# %%
# Given: route, the handoff you typed in Lab 25.5 (the package's run_supervise, lines 329 to 351).
def route(decision: NextStep | None, state: TeamState, max_handoffs: int | None) -> Command:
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


# %%
# TYPE THIS: check_finding, and its two lines in the lead's last move. The signatures and docstrings are given;
# you type the rest. The package's finished version is in dataflow/graphs/v7_supervisor.py: _latest_order_finding,
# _order_id_in_ticket and _rejected_note (lines 249 to 286) and the two lines in run_supervise (lines 322 to 327).
def check_finding(notes: list, ticket: str) -> dict | None:
    """A rejected note when the latest finding names an order id that is not in the ticket; None when it
    matches, or when there is no finding yet."""
    for note in reversed(notes):
        if not isinstance(note, dict) or note.get("rejected") or not note.get("order_id"):
            continue
        order_id = str(note["order_id"])
        if order_id.upper() in ticket.upper():
            return None
        return {"source": "supervise", "rejected": True, "reason": "finding names " + order_id + " which is not in the ticket"}
    return None


def lead_step(decision: NextStep | None, state: TeamState) -> Command:
    """The lead's last move: a finding that fails the check goes to a person; anything else is routed."""
    notes, ticket = list(state.get("notes") or []), str(state.get("ticket") or "")
    rejected = check_finding(notes, ticket)
    if rejected is not None:
        handoffs = int(state.get("handoffs") or 0) + 1
        return Command(goto="escalate", update={"next_step": "escalate", "handoffs": handoffs, "notes": [rejected]})
    return route(decision, state, MAX_HANDOFFS)


# BREAK: in lead_step, change rejected = check_finding(notes, ticket) to rejected = None (the call deleted) and run.
# The real specialist's run does not change. The stand-in's DF-9999 finding is no longer checked, so the lead can
# send it on to the writer, which parks and asks a person to approve a refund of 22.0 on order DF-9999, an order
# the customer never named. Put it back and run.

# %%
# Given, and walked: the lead node (one structured call, your lead_step, the call's tokens added to the team's own
# count) and the team, with the billing specialist passed in so the stand-in can take its place. The same graph as
# Lab 25.5 and the package's build_v7_supervisor (lines 660 to 676).
def make_lead(model):
    def supervise(state: TeamState) -> Command:
        asked = "Ticket:\n" + str(state.get("ticket") or "") + "\n\nNotes so far:\n" + str(state.get("notes") or [])
        result = model.with_structured_output(NextStep, include_raw=True).invoke(
            [{"role": "system", "content": SUPERVISE_SYSTEM}, {"role": "user", "content": asked}]
        )
        command = lead_step(result.get("parsed"), state)
        command.update["_usage_node"] = "supervise"
        add_usage(command.update, result)
        return command

    return supervise


def build_team(model, billing):
    builder = StateGraph(TeamState, context_schema=DeskContext)
    builder.add_node("supervise", make_lead(model), destinations=("billing", "policy", "writer", "escalate"))
    builder.add_node("billing", billing)
    builder.add_node("policy", build_policy_spec(model=model))
    builder.add_node("writer", lambda state: writer(state, model=model))
    builder.add_node("escalate", escalate_node)
    builder.add_edge(START, "supervise")
    builder.add_edge("billing", "supervise")
    builder.add_edge("policy", "supervise")
    builder.add_edge("writer", END)
    builder.add_edge("escalate", END)
    return builder.compile(checkpointer=InMemorySaver())


def run_ticket(team, thread_id: str, approve: bool) -> None:
    thread = {"configurable": {"thread_id": thread_id}, "recursion_limit": RECURSION_LIMIT}
    run = run_metered(team, {"ticket": T3005}, thread)
    bills.append(run)
    path = list(run["path"])
    state = team.get_state(thread)
    for note in state.values.get("notes") or []:
        print("note", note)
    if state.interrupts:
        print("parked at the writer, payload", state.interrupts[0].value)
        if approve:
            done = run_metered(team, Command(resume="approve"), thread)
            bills.append(done)
            path += done["path"]
            print("resumed with approve")
    final = team.get_state(thread)
    print("path", " > ".join(path), "| next", final.next)
    print("reply", " ".join(str(final.values.get("reply") or "").split()))
    print("refund rows", len(read_refunds()))


# %%
rows = [json.loads(line) for line in (root / "dataflow" / "data" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()]
T3005 = next(row["text"] for row in rows if row["ticket_id"] == "T-3005")
refunds_path = get_refunds_path()
if refunds_path.exists():
    refunds_path.unlink()
bills = []
print("ticket T-3005", T3005)

print("run 1: the real billing specialist")
run_ticket(build_team(chat, build_billing_spec(model=chat)), "lab-25-6-real", approve=True)

# %%
# The stand-in: misreading_billing from the course's test fixtures (tests/fixtures/arch_r2.py), labelled. It
# returns a finding for DF-9999 and makes no model call; the lead and the writer are the real model.
print("run 2: a stand-in billing specialist that misreads the ticket (tests/fixtures/arch_r2.py, misreading_billing)")
run_ticket(build_team(chat, misreading_billing), "lab-25-6-stand-in", approve=False)

# %%
print(bill_line(total_bill(bills)))
