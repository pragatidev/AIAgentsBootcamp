# %%
"""Lab 6.5: forget a customer completely.

What we build: one customer's memory on SQLite files in a temp folder. Fifteen items in C-2001's
drawer (the contact channel the desk saves on their ticket, and fourteen ticket notes) and two threads
on the desk, on which they gave their email address. Beside them, another customer, C-2099, and the
same customer id at another company. Then two forgets. The first is the one-call version: one
store.search, and delete what it returns. The second is forget_customer, which you type: page the
store until a search comes back empty, delete every thread the customer owns, and return a receipt
with the counts and the time. Last, a search of the database files themselves.

What you learn: why a store call has a page size (one search returns ten unless told otherwise),
why the thread is memory too (the email sits in the saved conversation, not in the store), what a
deletion receipt holds, and how to check a forget on the storage instead of trusting the code that
did it.

What will be true on your screen: items 15; the one-call forget deleting 10 and leaving 5, and the
thread still holding the email; the receipt (15 items deleted, 0 left, two threads gone, none left,
the time); 0 items and 0 thread rows left; the bytes found in each database file for the email and
the customer's drawer, before and, if a delete left them in the file, after a VACUUM; C-2099 and the
other company kept. Then the optional Postgres cell: run when DATAFLOW_PG_URL points at a running
Postgres, else skipped with the reason. One run on one day; what the files hold is read, not assumed.
Run python -m pytest tests/test_lab_04_06.py -q to test your forget_customer.
"""

from datetime import datetime, timezone
from pathlib import Path
import os
import sqlite3
import sys
import tempfile

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.sqlite import SqliteStore

import config
from dataflow.envelope import DeskContext
from dataflow.memory.desk import build_memory_desk, items_in, memory_namespace, remember, thread_on_file

TENANT = "dataflow"
CUSTOMER = "C-2001"
EMAIL = "priya@example.com"
# The threads a customer owns come from your own records; here each thread id starts with the customer id.
THREADS = [f"{CUSTOMER}-ticket-1", f"{CUSTOMER}-ticket-2"]
DRAWER = ".".join(memory_namespace(TENANT, CUSTOMER))


# %%
# TYPE THIS: forget_customer. Its finished copy is in dataflow/memory/desk.py.
# BREAK: replace the while loop with one pass, for item in store.search(ns): delete it, and delete
# nothing from the checkpointer. Run: five items are left, and the receipt lists both threads as left.
def forget_customer(store, checkpointer, tenant: str, customer_id: str, thread_ids: list[str]) -> dict:
    """Every item in the customer's namespace, page by page until none is left, then every thread; a receipt."""
    ns = memory_namespace(tenant, customer_id)
    deleted = 0
    while True:
        page = store.search(ns, limit=100)
        if not page:
            break
        for item in page:
            store.delete(item.namespace, item.key)
            deleted += 1
    for thread_id in thread_ids:
        checkpointer.delete_thread(thread_id)
    threads_left = [t for t in thread_ids if thread_on_file(checkpointer, t)]
    return {
        "tenant": tenant,
        "customer_id": customer_id,
        "store_items_deleted": deleted,
        "store_items_left": len(items_in(store, ns)),
        "threads_deleted": [t for t in thread_ids if t not in threads_left],
        "threads_left": threads_left,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


# %%
def one_call_forget(store, ns: tuple) -> int:
    """The course's first forget: one search, delete what it returned."""
    found = store.search(ns)
    for item in found:
        store.delete(item.namespace, item.key)
    return len(found)


def fill(store, saver) -> None:
    """Two tickets from C-2001 on the desk, one from C-2099, the notes, and the same id at another company."""
    desk = build_memory_desk(config.get_chat_model(reasoning=False), checkpointer=saver, store=store, tenant=TENANT)
    asks = [
        (THREADS[0], CUSTOMER, f"Please always email me at {EMAIL}, never call. Where is order DF-1001?"),
        (THREADS[1], CUSTOMER, "Hi again, it is Priya. Has the refund for DF-1001 gone through?"),
        ("C-2099-ticket-1", "C-2099", "Please call me, never email."),
    ]
    for thread, customer, text in asks:
        desk.invoke({"messages": [HumanMessage(content=text)]}, {"configurable": {"thread_id": thread}}, context=DeskContext(customer_id=customer, actor_id=customer))
    ns = memory_namespace(TENANT, CUSTOMER)
    if store.get(ns, "contact_channel") is None:
        print("note the model did not call save_contact_preference on this run; the lab files the channel itself")
        remember(store, ns, "contact_channel", "email", "stated by the customer")
    for i in range(14):
        remember(store, ns, f"note_{i:02d}", f"Ticket note {i}: asked about CSV upload speed", "desk note")
    remember(store, memory_namespace("acme", CUSTOMER), "contact_channel", "call", "stated by the customer")
    if store.get(memory_namespace(TENANT, "C-2099"), "contact_channel") is None:
        remember(store, memory_namespace(TENANT, "C-2099"), "contact_channel", "call", "stated by the customer")


def thread_has(saver, thread_id: str, text: str) -> bool:
    found = saver.get_tuple({"configurable": {"thread_id": thread_id}})
    return found is not None and text in str(found.checkpoint.get("channel_values", {}).get("messages", ""))


def found_in_files(folder: str) -> dict:
    """How many times the email and C-2001's drawer appear in the bytes of each database file."""
    out = {}
    for path in sorted(Path(folder).glob("*.db*")):
        data = path.read_bytes()
        out[path.name] = {"email": data.count(EMAIL.encode()), "drawer": data.count(DRAWER.encode())}
    return out


# %%
folder = tempfile.mkdtemp(prefix="lab_6_5_")
print("model", config.chat_model_id(), "files store.db and checkpoints.db in a temp folder")
with SqliteStore.from_conn_string(str(Path(folder) / "store.db")) as store, SqliteSaver.from_conn_string(str(Path(folder) / "checkpoints.db")) as saver:
    store.setup()
    fill(store, saver)
    ns = memory_namespace(TENANT, CUSTOMER)
    print("items", len(items_in(store, ns)))
    print("one_search_returns", len(store.search(ns)))

    # The first version.
    print("one_call_forget_deleted", one_call_forget(store, ns), "left", len(items_in(store, ns)))
    print("thread_still_has_email", thread_has(saver, THREADS[0], EMAIL))

    # Fill the drawer again, then the complete forget you typed.
    for i in range(14):
        remember(store, ns, f"note_{i:02d}", f"Ticket note {i}: asked about CSV upload speed", "desk note")
    remember(store, ns, "contact_channel", "email", "stated by the customer")
    print("items_again", len(items_in(store, ns)))
    receipt = forget_customer(store, saver, TENANT, CUSTOMER, THREADS)
    print("receipt", receipt)
    print("items_left", len(items_in(store, ns)))
    print("thread_rows_left", [t for t in THREADS if saver.get_tuple({"configurable": {"thread_id": t}}) is not None])
    print("C-2099_kept", store.get(memory_namespace(TENANT, "C-2099"), "contact_channel") is not None, "C-2099_thread_kept", saver.get_tuple({"configurable": {"thread_id": "C-2099-ticket-1"}}) is not None)
    print("other_company_kept", store.get(memory_namespace("acme", CUSTOMER), "contact_channel") is not None)

# %%
# The check on the storage itself, with every connection closed.
before = found_in_files(folder)
print("bytes_found_after_forget", before)
if any(v["email"] or v["drawer"] for v in before.values()):
    # A delete marks a row's space free; its bytes can stay in the file until VACUUM rewrites it. In WAL mode
    # the rewrite lands in the -wal file first, so the checkpoint copies it into the file before the close.
    for name in ("store.db", "checkpoints.db"):
        conn = sqlite3.connect(str(Path(folder) / name))
        conn.execute("VACUUM")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()
    print("bytes_found_after_vacuum", found_in_files(folder))

# %%
# Optional: the same forget on Postgres, the home once more than one copy of the desk runs.
PG_URL = os.environ.get("DATAFLOW_PG_URL", "").strip()
if not PG_URL:
    print("postgres skipped: DATAFLOW_PG_URL is not set. Start Postgres in Docker and set it to run this cell.")
else:
    try:
        import psycopg
        from langgraph.checkpoint.postgres import PostgresSaver
        from langgraph.store.postgres import PostgresStore

        with psycopg.connect(PG_URL, connect_timeout=5):
            pass
    except Exception as exc:  # noqa: BLE001
        print("postgres skipped:", type(exc).__name__, str(exc).strip().splitlines()[0][:160])
    else:
        COUNTS = {
            "store_rows": "select count(*) from store where prefix = %s",
            "checkpoints": "select count(*) from checkpoints where thread_id = any(%s)",
            "checkpoint_blobs_with_email": "select count(*) from checkpoint_blobs where position(convert_to(%s, 'UTF8') in blob) > 0",
            "checkpoint_writes_with_email": "select count(*) from checkpoint_writes where position(convert_to(%s, 'UTF8') in blob) > 0",
        }

        def rows() -> dict:
            args = {"store_rows": (DRAWER,), "checkpoints": (THREADS,), "checkpoint_blobs_with_email": (EMAIL,), "checkpoint_writes_with_email": (EMAIL,)}
            with psycopg.connect(PG_URL) as conn:
                return {name: conn.execute(sql, args[name]).fetchone()[0] for name, sql in COUNTS.items()}

        with PostgresStore.from_conn_string(PG_URL) as pg_store, PostgresSaver.from_conn_string(PG_URL) as pg_saver:
            pg_store.setup()
            pg_saver.setup()
            fill(pg_store, pg_saver)
            print("postgres_rows_before", rows())
            print("postgres_receipt", forget_customer(pg_store, pg_saver, TENANT, CUSTOMER, THREADS))
            print("postgres_rows_after", rows())
            print("postgres_C-2099_kept", pg_store.get(memory_namespace(TENANT, "C-2099"), "contact_channel") is not None, "other_company_kept", pg_store.get(memory_namespace("acme", CUSTOMER), "contact_channel") is not None)
