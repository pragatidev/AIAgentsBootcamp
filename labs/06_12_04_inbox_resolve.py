# %%
"""Lab 27.4: queue parked runs into an inbox and resolve them.

What we build: the approval inbox for the DataFlow desk. Three tickets land in the drop folder and the Lab 27.2 trigger
(the package's watch) runs the desk on each, one thread per ticket. list_parked asks the checkpointer which threads
exist and keeps the ones whose latest state waits on a person: those are the inbox's rows. resolve answers one row:
it resumes that one thread with the reviewer's answer, and the reviewer's name travels with it.

What you learn: the checkpoint store is the queue, so no separate table is needed. A row is resolved by its thread id,
and nothing else moves: one thread per answer. The actor rides the resume three ways: in the answer the parked node
reads, in the state, and in the run's context, which is where the refund tool reads who is acting, so the refund
row names the reviewer.

What will be true on your screen (lecture 27.4): the model line and two versions, the SQLite file and the refunds
file, the three tickets dropped (T-3001 and T-3009 ask for refunds, T-3002 asks where an order is), each thread
finished or parked, the inbox's rows oldest first with the order and the question, T-3001 approved and T-3009
rejected as reviewer-anna, each with the order its refund touched beside the order on the row, the inbox empty after,
the refunds file's rows, a note on the model, and the bill (a CallCounter on the desk: one classify call per ticket;
the resumes call no model). The model decides each ticket's route, so the screen shows what it decided. With the
break, resolve answers whichever row parked last instead of the one the reviewer named: approving T-3001 refunds
DF-1009, and rejecting T-3009 declines DF-1001, the opposite of both decisions.
"""

from importlib.metadata import version
from pathlib import Path
import json
import sqlite3
import sys
import time

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

import config
from dataflow.ambient.watcher import AMBIENT_DB, watch
from dataflow.envelope import DeskContext
from dataflow.graphs.v4_hitl import build_v4_hitl
from dataflow.graphs.v8_nightly import TICKETS_PATH
from dataflow.patterns.meter import CallCounter, bill_line
from dataflow.tools.refund import get_refunds_path, read_refunds

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))


# %%
# TYPE THIS: list_parked and resolve. The signature and docstring are given; you type the rest.
# The package's finished versions are in dataflow/ambient/inbox.py: _thread_ids_from_checkpointer and list_parked
# (lines 10 to 48) and resolve (lines 51 to 75). This resolve also hands the actor to the run's context, which the
# package's does not, so the refund row names the reviewer.
def list_parked(checkpointer, graph):
    """One row for every thread whose latest state waits on a person, oldest park first."""
    thread_ids = []
    for checkpoint in checkpointer.list(None):
        thread_id = checkpoint.config["configurable"]["thread_id"]
        if thread_id not in thread_ids:
            thread_ids.append(thread_id)
    rows = []
    for thread_id in thread_ids:
        snap = graph.get_state({"configurable": {"thread_id": thread_id}})
        if snap.interrupts:
            rows.append({"thread_id": thread_id, "ticket": snap.values.get("ticket") or "",
                         "payload": snap.interrupts[0].value, "parked_at": str(snap.created_at or "")})
    rows.sort(key=lambda row: (row["parked_at"], row["thread_id"]))
    return rows


def resolve(graph, thread_id, answer, actor):
    """Resume one thread with the reviewer's answer. Who answered travels with it."""
    config = {"configurable": {"thread_id": thread_id}}
    graph.invoke(Command(resume={"action": answer, "actor": actor}, update={"actor": actor}), config,
                 context=DeskContext(user_id=actor))
    values = graph.get_state(config).values
    return {"thread_id": thread_id, "actor": values.get("actor"), "reply": values.get("reply"),
            "refund": values.get("refund"), "decision": values.get("decision")}


# BREAK: in resolve, change the config line to
#     config = {"configurable": {"thread_id": list_parked(graph.checkpointer, graph)[-1]["thread_id"]}}
# and run. resolve now answers the row that parked last, whatever thread id the reviewer named. Read the two resolve
# lines: approving T-3001 touches DF-1009, rejecting T-3009 touches DF-1001. Put it back and run.

# %%
# Given: a clean SQLite file, refunds file and drop folder, three tickets as files, and the desk on SQLite.
DROP = Path(AMBIENT_DB).parent / "inbox_drop"
DROP.mkdir(parents=True, exist_ok=True)
for leftover in DROP.glob("*.json"):
    leftover.unlink()
for extra in ("", "-wal", "-shm"):
    Path(str(AMBIENT_DB) + extra).unlink(missing_ok=True)
get_refunds_path().unlink(missing_ok=True)
tickets = {}
for line in Path(TICKETS_PATH).read_text(encoding="utf-8").splitlines():
    if line.strip():
        row = json.loads(line)
        tickets[row["ticket_id"]] = row
for ticket_id in ("T-3001", "T-3009", "T-3002"):
    row = {key: tickets[ticket_id][key] for key in ("ticket_id", "customer_id", "text")}
    (DROP / f"{ticket_id}.json").write_text(json.dumps(row) + "\n", encoding="utf-8")
print("sqlite", Path(AMBIENT_DB).as_posix())
print("refunds file", get_refunds_path().as_posix())

meter = CallCounter()
conn = sqlite3.connect(str(AMBIENT_DB), check_same_thread=False)
saver = SqliteSaver(conn)
saver.setup()
desk = build_v4_hitl(checkpointer=saver, model=chat).with_config(callbacks=[meter])
started = time.perf_counter()
for row in watch(DROP, desk, once=True):
    print("thread", row["thread_id"], "|", "parked" if row["parked"] else "finished")

# %%
inbox = list_parked(saver, desk)
print("inbox rows", len(inbox))
for row in inbox:
    print("   row", row["thread_id"], "| order", row["payload"].get("order_id"), "|", row["payload"].get("question"))
on_row = {row["thread_id"]: row["payload"].get("order_id") for row in inbox}
for thread_id, answer in (("T-3001", "approve"), ("T-3009", "reject")):
    if thread_id not in on_row:
        print("resolve", thread_id, "| not in the inbox: the model did not route it to a refund this run")
        continue
    done = resolve(desk, thread_id, answer, "reviewer-anna")
    touched = (done["refund"] or {}).get("order_id")
    print("resolve", thread_id, answer, "as", done["actor"], "| row's order", on_row[thread_id], "| refund touched", touched,
          "| match", on_row[thread_id] == touched)
    print("   reply:", done["reply"])
seconds = round(time.perf_counter() - started, 1)
print("inbox rows after", len(list_parked(saver, desk)))
print("refunds file rows")
for row in read_refunds():
    print("  ", row)
conn.close()
print("note the inbox and the resumes call no model; each ticket costs the desk's classify call on the model .env picks, and that model chose each route")
print(bill_line({"calls": meter.calls, "tokens_in": meter.tokens_in, "tokens_out": meter.tokens_out, "seconds": seconds}))
