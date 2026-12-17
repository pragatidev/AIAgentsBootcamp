"""The memory desk on create_agent: namespace, typed write, profile read, lifetimes, a complete forget.

A scripted model stands in for the real one: it saves a contact channel when asked to be emailed or
called, looks an order up when one is named, and otherwise answers from what it was sent. No Ollama.
"""

import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.memory import InMemoryStore
from langgraph.store.sqlite import SqliteStore

from dataflow.envelope import DeskContext
from dataflow.memory import desk as memdesk
from dataflow.memory.profile import forget, profile_namespace, put_profile
from tests.fixtures.memory_model import MemoryCustomer


def ask(desk, thread: str, customer: str, text: str) -> dict:
    return desk.invoke(
        {"messages": [HumanMessage(content=text)]},
        {"configurable": {"thread_id": thread}},
        context=DeskContext(customer_id=customer, actor_id=customer),
    )


def test_namespace_is_tenant_then_customer_and_the_old_shape_stays_the_default():
    assert memdesk.memory_namespace("dataflow", "C-2001") == ("tenants", "dataflow", "customers", "C-2001")
    assert profile_namespace("C-2001") == ("customers", "C-2001")


def test_the_write_lands_in_the_callers_drawer_and_a_new_thread_reads_it():
    model, store, saver = MemoryCustomer(), InMemoryStore(), InMemorySaver()
    desk = memdesk.build_memory_desk(model, checkpointer=saver, store=store)
    ask(desk, "A", "C-2001", "Please always email me, never call.")
    items = store.search(("tenants", "dataflow"), limit=50)
    assert [(i.namespace, i.key, i.value["value"], i.value["source"]) for i in items] == [
        (("tenants", "dataflow", "customers", "C-2001"), "contact_channel", "email", "stated by the customer")
    ]
    # The same thread remembers what was asked first.
    out = ask(desk, "A", "C-2001", "What was the first thing I asked you?")
    assert out["messages"][-1].content == "The first thing you asked was: Please always email me, never call."
    # A new thread, same customer: the instructions already carry the preference.
    model.systems.clear()
    ask(desk, "B", "C-2001", "Has my refund gone through?")
    assert model.systems[-1].endswith("Saved preference: contact by email.")
    # Another customer on the same desk reads nothing.
    model.systems.clear()
    ask(desk, "C", "C-2099", "Has my refund gone through?")
    assert "Saved preference" not in model.systems[-1]
    assert store.search(memdesk.memory_namespace("dataflow", "C-2099")) == []
    # Another tenant's desk on the same store reads nothing either.
    other = memdesk.build_memory_desk(model, checkpointer=InMemorySaver(), store=store, tenant="acme")
    model.systems.clear()
    ask(other, "D", "C-2001", "Has my refund gone through?")
    assert "Saved preference" not in model.systems[-1]


def test_a_stranger_asking_about_another_customers_order_gets_no_part_of_it():
    # DF-1001 is C-2001's order. C-2099 asks about it on the memory desk: whose order it may be comes from the
    # envelope, so the lookup is a typed miss and nothing of C-2001's row reaches the stranger's thread.
    from dataflow.tools.orders import lookup_order_by_id

    row = lookup_order_by_id("DF-1001")
    assert row["customer_id"] == "C-2001"
    model = MemoryCustomer()
    desk = memdesk.build_memory_desk(model, checkpointer=InMemorySaver(), store=InMemoryStore())
    out = ask(desk, "S", "C-2099", "Where is order DF-1001?")
    on_thread = " ".join(str(m.content) for m in out["messages"][1:])
    for field in ("item", "status", "amount", "customer_id", "days_since_delivery"):
        assert str(row[field]) not in on_thread, field
    results = [m for m in out["messages"] if isinstance(m, ToolMessage)]
    assert [m.name for m in results] == ["lookup_my_order"]
    assert json.loads(results[0].content) == {"found": False, "order_id": "DF-1001", "reason": "not this customer's order"}
    assert "call lookup_my_order" in model.systems[-1]
    # The owner, on the same desk, gets the order.
    mine = ask(desk, "O", "C-2001", "Where is order DF-1001?")
    result = next(m for m in mine["messages"] if isinstance(m, ToolMessage))
    assert json.loads(result.content)["found"] is True and json.loads(result.content)["status"] == row["status"]


def test_the_write_rule_refuses_a_channel_off_the_list():
    store = InMemoryStore()
    runtime = SimpleNamespace(context=DeskContext(customer_id="C-2001"), store=store)
    assert memdesk.save_contact_preference.func(channel="sms", runtime=runtime).startswith("refused")
    assert store.search(("tenants",)) == []
    assert memdesk.save_contact_preference.func(channel="call", runtime=runtime) == "saved contact_channel=call"


def test_read_memory_drops_a_record_past_its_lifetime():
    store, now = InMemoryStore(), datetime(2026, 12, 17, tzinfo=timezone.utc)
    ns = memdesk.memory_namespace("dataflow", "C-2001")
    memdesk.remember(store, ns, "contact_channel", "email", "stated", written_at=now)
    memdesk.remember(store, ns, "mood", "annoyed about a late lamp", "stated", written_at=now - timedelta(days=8))
    out = memdesk.read_memory(store, ns, now=now)
    assert list(out["profile"]) == ["contact_channel"] and out["dropped"] == ["mood"]
    assert store.get(ns, "mood") is not None  # the read drops it from the view; it does not delete it
    assert memdesk.profile_line(out) == " Saved preference: contact by email."


def test_a_store_with_a_clock_gets_a_ttl_and_still_returns_the_item_until_a_sweep(tmp_path):
    with SqliteStore.from_conn_string(str(tmp_path / "s.db"), ttl={"refresh_on_read": False}) as store:
        store.setup()
        ns = memdesk.memory_namespace("dataflow", "C-2001")
        old = datetime.now(timezone.utc) - timedelta(days=8)
        memdesk.remember(store, ns, "mood", "annoyed", "stated", written_at=old)
        memdesk.remember(store, ns, "contact_channel", "email", "stated")
        time.sleep(2.1)  # SQLite keeps the expiry to the whole second
        assert store.get(ns, "mood") is not None
        assert memdesk.read_memory(store, ns)["dropped"] == ["mood"]
        assert store.sweep_ttl() == 1
        assert store.get(ns, "mood") is None and store.get(ns, "contact_channel") is not None


def test_forget_customer_pages_the_store_deletes_the_threads_and_keeps_everyone_else(tmp_path):
    store = InMemoryStore()
    saver = SqliteSaver(sqlite3.connect(str(tmp_path / "c.db"), check_same_thread=False))
    desk = memdesk.build_memory_desk(MemoryCustomer(), checkpointer=saver, store=store)
    ask(desk, "C-2001-t1", "C-2001", "Please email me at priya@example.com.")
    ask(desk, "C-2001-t2", "C-2001", "Hello again.")
    ask(desk, "C-2099-t1", "C-2099", "Hello.")
    ns = memdesk.memory_namespace("dataflow", "C-2001")
    for i in range(14):
        memdesk.remember(store, ns, f"note_{i:02d}", f"note {i}", "stated")
    memdesk.remember(store, memdesk.memory_namespace("acme", "C-2001"), "contact_channel", "call", "stated")
    memdesk.remember(store, memdesk.memory_namespace("dataflow", "C-2099"), "contact_channel", "call", "stated")
    assert len(memdesk.items_in(store, ns)) == 15 and len(store.search(ns)) == 10
    receipt = memdesk.forget_customer(store, saver, "dataflow", "C-2001", ["C-2001-t1", "C-2001-t2"])
    assert receipt["store_items_deleted"] == 15 and receipt["store_items_left"] == 0
    assert receipt["threads_deleted"] == ["C-2001-t1", "C-2001-t2"] and receipt["at"] and receipt["threads_left"] == []
    assert saver.get_tuple({"configurable": {"thread_id": "C-2001-t1"}}) is None
    assert saver.get_tuple({"configurable": {"thread_id": "C-2099-t1"}}) is not None
    assert store.search(memdesk.memory_namespace("acme", "C-2001")) and store.search(memdesk.memory_namespace("dataflow", "C-2099"))


def test_profile_forget_now_empties_a_namespace_of_fifteen():
    store = InMemoryStore()
    put_profile(store, "C-2001", "contact_channel", "email", source="stated")
    for i in range(14):
        store.put(profile_namespace("C-2001"), f"note_{i:02d}", {"text": f"note {i}"})
    assert len(forget(store, "C-2001")) == 15
    assert store.search(profile_namespace("C-2001"), limit=100) == []
