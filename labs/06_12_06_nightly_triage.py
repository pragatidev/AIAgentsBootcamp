# %%
"""Lab 27.5: portfolio: DataFlow desk v8 with a nightly triage.

What we build: the nightly job. One graph loads a day's tickets, fans out one worker per ticket with Send (each worker
runs the v4 desk on its own thread, so a refund parks where the inbox can find it), records the tickets past the cap
as skipped, and writes a report once every worker is done (the report node is added with defer=True, which Section
16 taught). schedule_local runs it now and says when it would have fired. Then a real one-minute cron on the local
`langgraph dev` server, made with langgraph_sdk on the nightly graph and the busiest date, watched until it runs once,
and deleted.

What you learn: the cap is the bill's ceiling. A busy day can bring any number of tickets; the fan sends at most CAP
workers and the rest are written down as skipped, never dropped, so the morning report accounts for every ticket. A
schedule is just a trigger that is a clock: cron schedules are read in UTC, and a cron you no longer need is deleted,
or it keeps running and keeps billing.

What will be true on your screen (lecture 27.5): the model line and two versions, the busiest date in tickets.jsonl
and its tickets, the cap, the time schedule_local would have fired, the report, how many workers ran and how many were
skipped, the parked refunds in the inbox, then a big day checked without running it (25 tickets: the fan sends 20 and
marks 5 skipped), the schedule cell, a note, and the bill (a CallCounter on the desk). On this file's busiest date
there are fewer tickets than the cap, so the cap does not bite there; the big day shows it. The schedule cell needs
`langgraph dev` running in a second terminal from the repo folder: with it, a one-minute cron on the nightly graph
(the busiest date as its input) fires once, the run it made and the report it wrote are listed, and the cron is
deleted; without it, the cell says how to start one. On a deployment the nightly job is scheduled the same way, once a
night; that hosted cron is printed as code and not run. With the break, the big day's fan sends all 25 and still marks 5 skipped, so the
counts no longer add up and nothing limits how many workers a day can start.
"""

from collections import Counter
from importlib.metadata import version
from pathlib import Path
import json
import sqlite3
import sys
import time
import urllib.request

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

import config
from dataflow.ambient.inbox import list_parked
from dataflow.ambient.watcher import AMBIENT_DB
from dataflow.graphs import v8_nightly
from dataflow.graphs.v4_hitl import build_v4_hitl
from dataflow.patterns.meter import CallCounter, bill_line
from dataflow.tools.refund import get_refunds_path

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))
CAP = 20


# %%
# TYPE THIS: fan and mark_skipped. The signature and docstring are given; you type the rest.
# The package's finished versions are fan and mark_skipped inside build_v8_nightly in dataflow/graphs/v8_nightly.py
# (lines 169 to 175 and 177 to 190; the package's cap is its max_workers argument, 20 by default).
def fan(state):
    """One Send to the worker for each of the day's tickets, up to the cap."""
    date = str(state.get("date") or "")
    tickets = list(state.get("tickets") or [])
    return [
        Send("worker", {"ticket": row, "date": date})
        for row in tickets[:CAP]
    ]


def mark_skipped(state):
    """The tickets past the cap, recorded in the results as skipped, never dropped."""
    extra = list(state.get("tickets") or [])[CAP:]
    if not extra:
        return {}
    return {
        "results": [
            {"ticket_id": row.get("ticket_id"), "skipped": True, "reason": "fan cap"}
            for row in extra
        ]
    }


# BREAK: in fan, delete [:CAP] so the line reads for row in tickets, and run. Read the big day's line: the fan sends all
# 25 and mark_skipped still records 5 as skipped, so the report would count 30 outcomes for 25 tickets, and nothing
# stops a day of a thousand tickets from starting a thousand workers. Put it back and run.

# %%
# Given: the nightly graph with your fan and mark_skipped. The worker and the edges are the package's
# (dataflow/graphs/v8_nightly.py lines 192 to 237); the report node is the package's write_report, deferred.
def build_nightly(desk, checkpointer):
    def load_day(state):
        return v8_nightly.load_day_tickets(str(state.get("date") or ""), CAP)

    def worker(state):
        row, date = dict(state.get("ticket") or {}), str(state.get("date") or "")
        thread_id = "nightly-" + date + "-" + str(row.get("ticket_id") or "")
        config = {"configurable": {"thread_id": thread_id}}
        result = desk.invoke({"ticket": str(row.get("text") or "")}, config)
        if desk.get_state(config).interrupts:
            return {"parked": [{"ticket_id": row.get("ticket_id"), "parked": True, "thread_id": thread_id}]}
        reply = result.get("reply") if isinstance(result, dict) else None
        return {"results": [{"ticket_id": row.get("ticket_id"), "parked": False, "thread_id": thread_id, "reply": reply}]}

    builder = StateGraph(v8_nightly.NightlyState)
    builder.add_node("load_day", load_day)
    builder.add_node("worker", worker, input_schema=v8_nightly.WorkerInput)
    builder.add_node("mark_skipped", mark_skipped)
    builder.add_node("report", v8_nightly.write_report, defer=True)
    builder.add_edge(START, "load_day")
    builder.add_conditional_edges("load_day", fan, ["worker"])
    builder.add_edge("load_day", "mark_skipped")
    builder.add_edge("mark_skipped", "report")
    builder.add_edge("worker", "report")
    builder.add_edge("report", END)
    return builder.compile(checkpointer=checkpointer)


tickets = [json.loads(line) for line in Path(v8_nightly.TICKETS_PATH).read_text(encoding="utf-8").splitlines() if line.strip()]
per_day = Counter(str(row.get("created_at") or "")[:10] for row in tickets)
most = max(per_day.values())
busiest = sorted(day for day, n in per_day.items() if n == most)
with_refund = [day for day in busiest if any("refund" in row["text"].lower() for row in tickets if row["created_at"][:10] == day)]
DATE = (with_refund or busiest)[0]
print("busiest date", DATE, "|", most, "tickets (ties broken toward a date with a refund ticket, so the inbox has a row)")
for row in tickets:
    if row["created_at"][:10] == DATE:
        print("   ", row["ticket_id"], row["text"])
print("cap", CAP)

# %%
for extra in ("", "-wal", "-shm"):
    Path(str(AMBIENT_DB) + extra).unlink(missing_ok=True)
get_refunds_path().unlink(missing_ok=True)
Path(AMBIENT_DB).parent.mkdir(parents=True, exist_ok=True)
conn = sqlite3.connect(str(AMBIENT_DB), check_same_thread=False)
saver = SqliteSaver(conn)
saver.setup()
meter = CallCounter()
desk = build_v4_hitl(checkpointer=saver, model=chat).with_config(callbacks=[meter])
nightly = build_nightly(desk, saver)
started = time.perf_counter()
out = v8_nightly.schedule_local(
    2, 0, lambda: nightly.invoke({"date": DATE}, {"configurable": {"thread_id": "nightly-" + DATE}}), run_now=True
)
seconds = round(time.perf_counter() - started, 1)
print("report", Path(out["report_path"]).name)
for line in out["report"].splitlines():
    print("   " + line)
ran = [r for r in out.get("results", []) if not r.get("skipped")] + list(out.get("parked", []))
print("workers ran", len(ran), "| skipped", sum(1 for r in out.get("results", []) if r.get("skipped")))
inbox = list_parked(saver, build_v4_hitl(checkpointer=saver, model=chat))
print("inbox rows", len(inbox))
for row in inbox:
    print("   row", row["thread_id"], "|", row["payload"].get("question"))
conn.close()

# %%
big = {"date": DATE, "tickets": [dict(tickets[i % len(tickets)], ticket_id=f"BIG-{i:02d}") for i in range(25)]}
print("a big day, checked without running it:", len(big["tickets"]), "tickets | fan sends", len(fan(big)),
      "| marked skipped", len(mark_skipped(big).get("results", [])))

# %%
# Given: the schedule cell. A real one-minute cron on the local langgraph dev server, then the hosted shape as code.
# The local cron runs the nightly graph from langgraph.json on the busiest date, every minute until it is deleted.
# On a deployment the nightly graph is scheduled the same way, once a night.
LOCAL_SERVER = "http://127.0.0.1:2024"


def server_up(url):
    try:
        with urllib.request.urlopen(url + "/ok", timeout=3) as answer:
            return answer.status == 200
    except Exception:
        return False


if server_up(LOCAL_SERVER):
    from langgraph_sdk import get_sync_client

    client = get_sync_client(url=LOCAL_SERVER)
    assistant = client.assistants.search(graph_id="nightly")[0]
    thread = client.threads.create()
    cron = client.crons.create_for_thread(thread["thread_id"], assistant["assistant_id"], schedule="* * * * *",
                                          input={"date": DATE})
    print("local cron", cron["cron_id"], "| schedule * * * * * (UTC) | next run", cron.get("next_run_date"))
    runs, waited = [], time.perf_counter()
    while time.perf_counter() - waited < 180:
        runs = client.runs.list(thread["thread_id"])
        if runs and runs[-1]["status"] not in ("pending", "running"):
            break
        time.sleep(5)
    for run in runs:
        print("   run", run["run_id"], "| status", run["status"], "| created", run["created_at"])
    values = client.threads.get_state(thread["thread_id"])["values"] or {}
    print("   thread status", client.threads.get(thread["thread_id"])["status"], "| the report the server's run wrote:")
    for line in str(values.get("report") or "(none)").splitlines():
        print("      " + line)
    client.crons.delete(cron["cron_id"])
    left = [c["cron_id"] for c in client.crons.search(assistant_id=assistant["assistant_id"])]
    print("cron deleted | crons left on the nightly graph", left)
    print("note the server's run made its own model calls; they are not in this lab's bill")
else:
    print("no langgraph dev server at", LOCAL_SERVER, "| to watch a real cron fire, run langgraph dev --no-browser in a "
          "second terminal from the repo folder, then run this cell again")
HOSTED_CRON = (
    "client = get_sync_client(url='https://your-deployment.us.langgraph.app')\n"
    "client.crons.create(assistant_id='nightly', schedule='0 2 * * *', input={'date': '" + DATE + "'})\n"
)
print("hosted cron (needs a LangSmith Deployment; shown as code, not run):")
print(HOSTED_CRON, end="")
print("note each ticket costs the desk's classify call on the model .env picks; the fan, the report and the schedule call no model")
print(bill_line({"calls": meter.calls, "tokens_in": meter.tokens_in, "tokens_out": meter.tokens_out, "seconds": seconds}))
