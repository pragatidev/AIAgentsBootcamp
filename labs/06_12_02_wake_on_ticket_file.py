# %%
"""Lab 27.2: an agent that wakes on a new ticket file.

What we build: a trigger. A ticket lands as a JSON file in a drop folder; on_new_ticket reads it, names a thread after
the ticket id, runs the DataFlow v4 desk on that thread (the Section 14 desk, with its refund gate), and reports
whether the run finished or parked. watch_once hands every file in the folder to it, one at a time. The desk keeps its
checkpoints in a SQLite file, so a parked run outlives the process that parked it.

What you learn: a background agent is the same desk with a different door: nobody typed, a file arrived. The trigger
is tiny and dumb by design; the desk thinks. The thread name is the reviewer's handle: one ticket, one thread, so a
parked refund can be found and resumed later by another process. And one inbox gets one worker, so two runs never
write to one thread at once.

What will be true on your screen (lecture 27.2): the model line and two versions, the drop folder and the SQLite file,
the two files dropped (T-3001, a refund request, and T-3002, a status question), one line per file with its thread
and whether it finished (with the reply) or parked (with the question it waits on), then a fresh saver opened on the
same SQLite file and the threads it finds there, parked or finished; a note on the model; the bill (a CallCounter on
the desk: one classify call per ticket). The model decides each ticket's route, so the screen shows what it decided.
With the break, both tickets run on the one thread "inbox". On this pin, new input on a thread whose run is parked
starts a fresh run there and the parked step is dropped without an error: T-3002 lands on top of T-3001's parked
refund, and the fresh saver finds no parked run at all. Nobody is told the refund request is gone.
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

import config
from dataflow.ambient.watcher import AMBIENT_DB
from dataflow.graphs.v4_hitl import build_v4_hitl
from dataflow.graphs.v8_nightly import TICKETS_PATH
from dataflow.patterns.meter import CallCounter, bill_line

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))


# %%
# TYPE THIS: on_new_ticket and watch_once. The signature and docstring are given; you type the rest.
# The package's finished versions are on_new_ticket and watch in dataflow/ambient/watcher.py (lines 14 to 34 and 37
# to 51; the package's watch can also keep polling, which this lab does not need).
def on_new_ticket(path, graph):
    """A file landed: run the desk on a thread named for the ticket, and say whether it finished or parked."""
    row = json.loads(Path(path).read_text(encoding="utf-8"))
    thread_id = str(row.get("ticket_id") or Path(path).stem)
    config = {"configurable": {"thread_id": thread_id}}
    result = graph.invoke({"ticket": str(row.get("text") or "")}, config)
    snap = graph.get_state(config)
    out = {"thread_id": thread_id, "parked": bool(snap.interrupts), "reply": result.get("reply")}
    if out["parked"]:
        out["payload"] = snap.interrupts[0].value
    return out


def watch_once(folder, graph):
    """Every .json file in the folder, in name order, through on_new_ticket. One worker: one file at a time."""
    results = []
    for path in sorted(Path(folder).glob("*.json")):
        results.append(on_new_ticket(path, graph))
    return results


# BREAK: in on_new_ticket, change the thread_id line to thread_id = "inbox" and run. Every ticket now runs on one
# thread. T-3002 arrives on the thread where T-3001's refund is parked; the pin starts a fresh run there and drops
# the parked step without an error, so the fresh saver finds no parked run and the refund request is simply gone.
# Put it back and run.

# %%
# Given: a clean drop folder and SQLite file, the two tickets written as files, and the desk on SQLite.
DROP = Path(AMBIENT_DB).parent / "inbox_drop"
DROP.mkdir(parents=True, exist_ok=True)
for leftover in DROP.glob("*.json"):
    leftover.unlink()
for extra in ("", "-wal", "-shm"):
    Path(str(AMBIENT_DB) + extra).unlink(missing_ok=True)
tickets = {}
for line in Path(TICKETS_PATH).read_text(encoding="utf-8").splitlines():
    if line.strip():
        row = json.loads(line)
        tickets[row["ticket_id"]] = row
for ticket_id in ("T-3001", "T-3002"):
    row = {key: tickets[ticket_id][key] for key in ("ticket_id", "customer_id", "text")}
    (DROP / f"{ticket_id}.json").write_text(json.dumps(row) + "\n", encoding="utf-8")
print("drop folder", DROP.as_posix())
print("sqlite", Path(AMBIENT_DB).as_posix())
print("files dropped", sorted(p.name for p in DROP.glob("*.json")))

meter = CallCounter()
conn = sqlite3.connect(str(AMBIENT_DB), check_same_thread=False)
saver = SqliteSaver(conn)
saver.setup()
desk = build_v4_hitl(checkpointer=saver, model=chat).with_config(callbacks=[meter])

# %%
started = time.perf_counter()
results = watch_once(DROP, desk)
seconds = round(time.perf_counter() - started, 1)
for row in results:
    if row["parked"]:
        print("thread", row["thread_id"], "| parked | asks:", row["payload"].get("question"))
    else:
        print("thread", row["thread_id"], "| finished | reply:", row["reply"])
conn.commit()
conn.close()

# %%
# Given: a fresh saver on the same file, as a reviewer's process would open it later.
fresh_conn = sqlite3.connect(str(AMBIENT_DB), check_same_thread=False)
fresh = SqliteSaver(fresh_conn)
fresh_desk = build_v4_hitl(checkpointer=fresh, model=chat)
threads = []
for checkpoint in fresh.list(None):
    thread_id = checkpoint.config["configurable"]["thread_id"]
    if thread_id not in threads:
        threads.append(thread_id)
parked = 0
print("fresh saver on the same file finds threads", sorted(threads))
for thread_id in sorted(threads):
    snap = fresh_desk.get_state({"configurable": {"thread_id": thread_id}})
    if snap.interrupts:
        parked += 1
        print("   thread", thread_id, "| parked | asks:", snap.interrupts[0].value.get("question"))
    else:
        print("   thread", thread_id, "| finished | ticket:", snap.values.get("ticket"))
print("parked runs the fresh saver found", parked)
fresh_conn.close()
print("note the trigger calls no model; each ticket costs the desk's classify call on the model .env picks, and that model chose each route")
print(bill_line({"calls": meter.calls, "tokens_in": meter.tokens_in, "tokens_out": meter.tokens_out, "seconds": seconds}))
