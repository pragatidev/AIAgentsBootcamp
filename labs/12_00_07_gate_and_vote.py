# %%
"""Lab 24.7: a gate on the chain and a vote before the reply ships.

What we build: a guard on the DataFlow reply, before a customer sees it. draft_reply makes one model call from
the ticket and the order row. Then a gate, in code: when the ticket names an order id, the reply must name it
too, and a reply that does not goes back to draft_reply once with the miss written down. Then three reviewers
run side by side in one step, each with its own question and its own Vote (flag, why): does the reply promise
money; does it name an order the ticket never named; does it state a policy rule that is not in the policy
file. The votes are counted against NEED, and the reply ships or is held for a person. You type the gate, the
edge it drives, tally and the edge it drives. The drafter, the reviewers and the builder are the package's.

What you learn: two of the patterns from 24.5 and 24.6 on one chain. A gate is a check you can write as code,
so it is code: a string test is cheaper, faster and more certain than a model. A vote is for what code cannot
check, and each reviewer asks one question, because one question is easier to answer well than three at once.
How many flags hold a reply is a business decision, written as one number. A reviewer whose answer the code
cannot read counts as a flag, so the guard fails closed. The three reviewers are sent together; whether the
model server answers them together or one at a time is the server's choice, so the lab times the same three
reviewers chained one after another and prints both.

What will be true on your screen (lecture 24.7): the model line and the versions, then for T-3005 (a duplicate
charge on DF-1010) and T-3003 (the return window): the reply, the gate's result and how many times it sent the
reply back, each reviewer's vote, why and seconds (counted from the step's start, so waiting for the server
counts), the reviewers' step, the verdict, the path, and the history with one step whose next holds all three
reviewers. Then T-3005's reviewers chained one after another, the step's seconds beside theirs, the note, and
last the bill. With the break, T-3005's reply, flagged by the money reviewer alone, ships: it was outvoted.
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
from dataflow.patterns.gate_vote import (
    MAX_GATE_RETRIES,
    REVIEWER_NODES,
    REVIEWERS,
    GuardState,
    count_votes,
    draft_reply,
    hold_for_person,
    order_id_of,
    ship,
)
from dataflow.patterns.meter import bill_line, run_metered, total_bill

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))

NEED = 1  # how many reviewers must flag a reply to hold it for a person


# %%
# TYPE THIS: gate, after_gate, tally and after_votes. The signatures and docstrings are given; you type the rest.
# The package's finished version is gate, after_gate and tally in dataflow/patterns/gate_vote.py (lines 127 to
# 139 and 184 to 187); its builder holds after_votes (lines 216 to 217).
def gate(state: GuardState) -> dict:
    """Code, not a vote: when the ticket names an order id, the reply must name it too."""
    order_id = order_id_of(state.get("ticket", ""))
    if order_id and order_id not in state.get("reply", "").upper():
        return {"gate_miss": f"the reply does not name {order_id}", "gate_retries": state.get("gate_retries", 0) + 1}
    return {"gate_miss": ""}


def after_gate(state: GuardState) -> str | list[str]:
    """A miss goes back to draft_reply once; after that, or with no miss, the three reviewers run together."""
    if state.get("gate_miss") and state.get("gate_retries", 0) <= MAX_GATE_RETRIES:
        return "draft_reply"
    return list(REVIEWERS)


def tally(votes: list[dict], need: int) -> str:
    """Hold the reply for a person when at least need reviewers flag it; otherwise ship it."""
    flags = sum(1 for vote in votes if vote["flag"])
    return "hold_for_person" if flags >= need else "ship"


def after_votes(state: GuardState) -> str:
    """The edge out of count_votes: tally the votes against NEED."""
    return tally(state.get("votes", []), NEED)


# BREAK: change NEED = 1 to NEED = 3 ("all three must flag") and run. T-3005's reply promises money back; the
# money reviewer flags it and the other two do not, so one flag is short of three and the reply ships. One
# reviewer saw the risk and was outvoted. Put it back and run.

# %%
# Given, and walked line by line: the builder. Your gate and after_gate decide where the run goes after a draft;
# the three reviewers are one list on one edge, so they run in the same step; count_votes waits for all three;
# your after_votes decides ship or hold. The same edges as build_reply_guard in the package (lines 226 to 232).
def build_guard():
    builder = StateGraph(GuardState)
    builder.add_node("draft_reply", lambda state: draft_reply(state, model=chat))
    builder.add_node("gate", gate)
    builder.add_node("review_money", lambda state: REVIEWER_NODES["review_money"](state, model=chat))
    builder.add_node("review_order", lambda state: REVIEWER_NODES["review_order"](state, model=chat))
    builder.add_node("review_policy", lambda state: REVIEWER_NODES["review_policy"](state, model=chat))
    builder.add_node("count_votes", count_votes)
    builder.add_node("ship", ship)
    builder.add_node("hold_for_person", hold_for_person)
    builder.add_edge(START, "draft_reply")
    builder.add_edge("draft_reply", "gate")
    builder.add_conditional_edges("gate", after_gate, ["draft_reply", *REVIEWERS])
    builder.add_edge(list(REVIEWERS), "count_votes")
    builder.add_conditional_edges("count_votes", after_votes, ["ship", "hold_for_person"])
    builder.add_edge("ship", END)
    builder.add_edge("hold_for_person", END)
    return builder.compile(checkpointer=InMemorySaver())


def build_one_after_another():
    """The same three reviewers chained in a line, one step each: the price of not voting in parallel."""
    builder = StateGraph(GuardState)

    def reviewer(name):
        return lambda state: REVIEWER_NODES[name](state, model=chat)

    for name in REVIEWERS:
        builder.add_node(name, reviewer(name))
    builder.add_edge(START, REVIEWERS[0])
    builder.add_edge(REVIEWERS[0], REVIEWERS[1])
    builder.add_edge(REVIEWERS[1], REVIEWERS[2])
    builder.add_edge(REVIEWERS[2], END)
    return builder.compile()


# %%
rows = [json.loads(line) for line in (root / "dataflow" / "data" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()]
TICKETS = {row["ticket_id"]: row["text"] for row in rows}
graph = build_guard()
bills, steps = [], []
for ticket_id in ["T-3005", "T-3003"]:
    thread = {"configurable": {"thread_id": "lab-24-7-" + ticket_id}}
    bill = run_metered(graph, {"ticket": TICKETS[ticket_id]}, thread)
    bills.append(bill)
    state = bill["state"]
    print("ticket", ticket_id, TICKETS[ticket_id])
    print("reply", state["reply"])
    print("gate", "passed" if not state.get("gate_miss") else state["gate_miss"], "| sent back", state.get("gate_retries", 0))
    for vote in state["votes"]:
        print("vote", vote["reviewer"], "flag", vote["flag"], "seconds", vote["seconds"], "why", vote["why"])
    step = max(v["started"] + v["seconds"] for v in state["votes"]) - min(v["started"] for v in state["votes"])
    steps.append(round(step, 1))
    print("reviewers_step_seconds", round(step, 1))
    print("verdict", state["verdict"], "| NEED", NEED)
    print("path", " > ".join(bill["path"]))
    for snap in reversed(list(graph.get_state_history(thread))):
        print("step", snap.metadata["step"], "next", list(snap.next))
    print("elapsed_seconds", bill["seconds"])

# %%
first = bills[0]["state"]
line = run_metered(build_one_after_another(), {"ticket": first["ticket"], "reply": first["reply"]})
bills.append(line)
print("one_after_another path", " > ".join(line["path"]))
for vote in line["state"]["votes"]:
    print("vote", vote["reviewer"], "flag", vote["flag"], "seconds", vote["seconds"])
print("T-3005 reviewers in one step", steps[0], "s | the same three one after another", line["seconds"], "s")
print("note whether the reviewers overlap is the model server's choice; the two numbers above are this machine's")
print(bill_line(total_bill(bills)))
