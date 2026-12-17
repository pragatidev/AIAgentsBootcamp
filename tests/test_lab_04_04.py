"""Lab 04.04, read_memory typed by the student, against the desk's own reader, and the profile across tickets.

The typed reader is loaded on its own (running the lab starts a second process on the live model).
The desk is run with a scripted model on SQLite files in a temp folder. No Ollama.
"""

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.sqlite import SqliteStore

from dataflow.envelope import DeskContext
from dataflow.memory import desk as memdesk
from tests.fixtures.memory_model import MemoryCustomer

LAB = Path(__file__).resolve().parents[1] / "labs" / "04_04_profile_across_tickets.py"
NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
NS = ("tenants", "dataflow", "customers", "C-2001")


def typed(source: str) -> dict:
    code = source[source.index("def read_memory(") : source.index("\n# %%", source.index("def read_memory("))]
    scope: dict = {}
    exec("from datetime import datetime, timezone\nfrom dataflow.memory.desk import lifetime\n" + code, scope)
    return scope


@pytest.fixture
def store(tmp_path):
    with SqliteStore.from_conn_string(str(tmp_path / "store.db"), ttl={"refresh_on_read": False}) as s:
        s.setup()
        memdesk.remember(s, NS, "contact_channel", "email", "stated by the customer", written_at=NOW - timedelta(days=2), now=NOW)
        memdesk.remember(s, NS, "mood", "annoyed", "stated by the customer", written_at=NOW - timedelta(days=8), now=NOW)
        memdesk.remember(s, NS, "plan", "starter", "stated by the customer", written_at=NOW - timedelta(days=30), now=NOW)
        yield s


@pytest.mark.parametrize("which", ["module", "lab"])
def test_read_memory_both_copies(store, which):
    read = memdesk.read_memory if which == "module" else typed(LAB.read_text(encoding="utf-8"))["read_memory"]
    out = read(store, NS, now=NOW)
    assert sorted(out["profile"]) == ["contact_channel", "plan"] and out["dropped"] == ["mood"]
    assert out["profile"]["contact_channel"]["source"] == "stated by the customer"
    assert read(store, ("tenants", "dataflow", "customers", "C-2099"), now=NOW) == {"profile": {}, "dropped": []}


def test_the_break_lets_last_weeks_mood_through(store):
    source = LAB.read_text(encoding="utf-8")
    broken = source.replace("        if now - written > lifetime(item.key):\n            dropped.append(item.key)\n            continue\n", "", 1)
    assert broken != source
    out = typed(broken)["read_memory"](store, NS, now=NOW)
    assert "mood" in out["profile"] and out["dropped"] == []


def test_a_second_ticket_on_the_same_files_reads_the_channel_not_the_stale_mood(tmp_path):
    db, cp = str(tmp_path / "store.db"), str(tmp_path / "checkpoints.db")
    with SqliteStore.from_conn_string(db, ttl={"refresh_on_read": False}) as s, SqliteSaver.from_conn_string(cp) as saver:
        s.setup()
        desk = memdesk.build_memory_desk(MemoryCustomer(), checkpointer=saver, store=s)
        desk.invoke({"messages": [HumanMessage(content="Please email me.")]}, {"configurable": {"thread_id": "t1"}}, context=DeskContext(customer_id="C-2001"))
        memdesk.remember(s, NS, "mood", "annoyed", "earlier ticket", written_at=datetime.now(timezone.utc) - timedelta(days=8))
    time.sleep(2.1)  # SQLite keeps the expiry to the whole second
    model = MemoryCustomer()
    with SqliteStore.from_conn_string(db, ttl={"refresh_on_read": False}) as s, SqliteSaver.from_conn_string(cp) as saver:
        desk = memdesk.build_memory_desk(model, checkpointer=saver, store=s)
        desk.invoke({"messages": [HumanMessage(content="Hi again.")]}, {"configurable": {"thread_id": "t2"}}, context=DeskContext(customer_id="C-2001"))
        assert model.systems[-1].endswith("Saved preference: contact by email.")
        assert s.get(NS, "mood") is not None  # the store's clock ran out; get still returns it
        assert s.sweep_ttl() == 1 and s.get(NS, "mood") is None
        assert sorted({c.config["configurable"]["thread_id"] for c in saver.list(None)}) == ["t1", "t2"]
        stranger = MemoryCustomer()
        memdesk.build_memory_desk(stranger, checkpointer=saver, store=s).invoke(
            {"messages": [HumanMessage(content="Hello.")]}, {"configurable": {"thread_id": "t3"}}, context=DeskContext(customer_id="C-2099")
        )
        assert "Saved preference" not in stranger.systems[-1] and "Also on file" not in stranger.systems[-1]
