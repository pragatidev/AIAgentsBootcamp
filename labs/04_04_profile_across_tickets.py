# %%
"""Lab 6.4: the desk remembers a customer across two tickets.

What we build: the desk from lab 6.2 on a store that outlives the process: a SQLite file in a temp
folder, with the threads in a second SQLite file beside it. Every memory is a record with a value, a
source and a date; each kind has a lifetime (LIFETIMES in dataflow/memory/profile.py: a contact
channel a year, a mood a day), and remember gives the store the same clock as a ttl. You type
read_memory, the reader the desk's instructions use before every call: it drops a record past its
kind's lifetime. Then three tickets. Ticket one: C-2001 asks to be emailed, and the desk saves it
through the typed tool; the lab also files the mood an earlier ticket wrote eight days ago, since a
lab cannot wait eight days. Ticket two runs in a new process on the same files. Ticket three is
another customer.

What you learn: the write rule in code (one typed tool, email or call), the record (value, source,
written_at), a lifetime per kind, and the trap: a store's clock is not a delete. An expired item still
comes back from get until a sweep removes it, so the read checks the date itself.

What will be true on your screen: ticket one's tools and the profile it left, each fact with its
source and date; ticket two, from a new process id, reading contact_channel email into its
instructions, with mood in dropped and no mood in the instructions; the store's get still returning
the mood before the sweep, sweep_removed 1, and nothing after; ticket three's empty profile. One run
on one day: if the model does not call the save tool, the screen says so.
Run python -m pytest tests/test_lab_04_04.py -q to test your read_memory.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.sqlite import SqliteStore

import config
from dataflow.envelope import DeskContext
from dataflow.memory.desk import SYSTEM, build_memory_desk, lifetime, memory_namespace, remember

TENANT = "dataflow"
# The store's clock: no default lifetime (each kind sets its own), and a read does not reset it.
TTL = {"default_ttl": None, "refresh_on_read": False}
LAB_FILE = root / "labs" / "04_04_profile_across_tickets.py"


# %%
# TYPE THIS: read_memory. Its finished copy is in dataflow/memory/desk.py.
# BREAK: delete the if block, "if now - written > lifetime(item.key):" and the two lines under it, and
# run. Ticket two's instructions now carry last week's mood. Put them back.
def read_memory(store, namespace: tuple, now: datetime | None = None) -> dict:
    """The customer's records as the model may see them: one past its kind's lifetime is dropped."""
    now = now or datetime.now(timezone.utc)
    kept, dropped = {}, []
    for item in store.search(namespace, limit=100):
        written = datetime.fromisoformat(item.value["written_at"])
        if now - written > lifetime(item.key):
            dropped.append(item.key)
            continue
        kept[item.key] = item.value
    return {"profile": kept, "dropped": sorted(dropped)}


# %%
def ticket(folder: str, thread: str, customer: str, text: str) -> None:
    """One ticket on the files in folder: open the store and the threads, run the desk once, close them."""
    seen: list[str] = []
    with SqliteStore.from_conn_string(str(Path(folder) / "store.db"), ttl=TTL) as store, SqliteSaver.from_conn_string(
        str(Path(folder) / "checkpoints.db")
    ) as saver:
        store.setup()
        desk = build_memory_desk(
            config.get_chat_model(reasoning=False), checkpointer=saver, store=store, tenant=TENANT, seen_prompts=seen, reader=read_memory
        )
        out = desk.invoke(
            {"messages": [HumanMessage(content=text)]},
            {"configurable": {"thread_id": thread}},
            context=DeskContext(customer_id=customer, actor_id=customer),
        )
        memory = read_memory(store, memory_namespace(TENANT, customer))
        print("ticket", thread, "customer", customer, "process", os.getpid())
        print("  ask", text)
        print("  tools", [c["name"] for m in out["messages"] for c in (getattr(m, "tool_calls", None) or [])])
        print("  instructions_profile", repr(seen[-1][len(SYSTEM) :].strip()) if seen else None)
        print("  profile", {k: (v["value"], v["source"], v["written_at"][:10]) for k, v in memory["profile"].items()})
        print("  dropped", memory["dropped"])
        print("  reply", str(out["messages"][-1].content).strip().replace("\n", " ")[:240])
        print("  threads_on_file", sorted({c.config["configurable"]["thread_id"] for c in saver.list(None)}))


# The second process: ticket two, started by the main run below with the folder to open.
if len(sys.argv) == 3 and sys.argv[1] == "--ticket-two":
    ticket(sys.argv[2], "C-2001-ticket-2", "C-2001", "Hi again. Has the refund for DF-1001 gone through?")
    raise SystemExit(0)


# %%
folder = tempfile.mkdtemp(prefix="lab_6_4_")
print("model", config.chat_model_id(), "tenant", TENANT, "files store.db and checkpoints.db in a temp folder")
ticket(folder, "C-2001-ticket-1", "C-2001", "Please always email me, never call. Where is order DF-1001?")
with SqliteStore.from_conn_string(str(Path(folder) / "store.db"), ttl=TTL) as store:
    ns = memory_namespace(TENANT, "C-2001")
    if store.get(ns, "contact_channel") is None:
        print("note the model did not call save_contact_preference on this run")
    written = datetime.now(timezone.utc) - timedelta(days=8)
    remember(store, ns, "mood", "annoyed that the lamp came late", "stated by the customer on an earlier ticket", written_at=written)
    print("filed mood written_at", written.date().isoformat(), "lifetime", lifetime("mood"))

# %%
# Ticket two, in a new process on the same two files.
child = subprocess.run(
    [sys.executable, str(LAB_FILE), "--ticket-two", folder], capture_output=True, text=True, encoding="utf-8", env=os.environ.copy()
)
print("ticket two: a new process, parent", os.getpid())
print(child.stdout.rstrip())
if child.returncode:
    print("ticket_two_exit", child.returncode, child.stderr.strip().splitlines()[-1:] if child.stderr else "")

# %%
# The store's own clock: the mood is past its ttl, and get still returns it until a sweep runs.
with SqliteStore.from_conn_string(str(Path(folder) / "store.db"), ttl=TTL) as store:
    ns = memory_namespace(TENANT, "C-2001")
    print("store_get_mood_before_sweep", store.get(ns, "mood") is not None)
    print("sweep_removed", store.sweep_ttl())
    print("store_get_mood_after_sweep", store.get(ns, "mood") is not None)
    print("keys_left", sorted(item.key for item in store.search(ns, limit=100)))

# %%
# Ticket three: another customer, same files.
ticket(folder, "C-2099-ticket-1", "C-2099", "Has my refund gone through?")
