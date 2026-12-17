"""Lab 04.06, forget_customer typed by the student, the lab on SQLite files, and the break.

A scripted model stands in for the real one here, and only here (tests/fixtures/memory_model.py).
DATAFLOW_PG_URL is removed, so the Postgres cell says it is skipped. No Ollama, no Docker.
"""

import ast
import runpy
import sqlite3
from pathlib import Path

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.memory import InMemoryStore

import config
from dataflow.memory import desk as memdesk
from tests.fixtures.lab_copy import lab_copy
from tests.fixtures.memory_model import MemoryCustomer

LAB = Path(__file__).resolve().parents[1] / "labs" / "04_06_forget_a_customer.py"
LOOP = """    while True:
        page = store.search(ns, limit=100)
        if not page:
            break
        for item in page:
            store.delete(item.namespace, item.key)
            deleted += 1
    for thread_id in thread_ids:
        checkpointer.delete_thread(thread_id)
"""
ONE_PASS = """    for item in store.search(ns):
        store.delete(item.namespace, item.key)
        deleted += 1
"""


@pytest.fixture
def run_lab(monkeypatch, capsys):
    def run(path: Path = LAB):
        monkeypatch.delenv("DATAFLOW_PG_URL", raising=False)
        monkeypatch.setattr(config, "get_chat_model", lambda **kw: MemoryCustomer())
        lab = runpy.run_path(str(path), run_name="__main__")
        return lab, capsys.readouterr().out.splitlines()

    return run


def value(out: list[str], key: str):
    line = next(line for line in out if line.startswith(key + " "))
    return ast.literal_eval(line[len(key) + 1 :])


@pytest.mark.parametrize("which", ["module", "lab"])
def test_forget_customer_both_copies(run_lab, tmp_path, which):
    lab, _ = run_lab()
    forget = memdesk.forget_customer if which == "module" else lab["forget_customer"]
    store = InMemoryStore()
    saver = SqliteSaver(sqlite3.connect(str(tmp_path / "c.db"), check_same_thread=False))
    desk = memdesk.build_memory_desk(MemoryCustomer(), checkpointer=saver, store=store)
    for thread in ("C-2001-ticket-1", "C-2001-ticket-2"):
        desk.invoke({"messages": [("user", "Please email me.")]}, {"configurable": {"thread_id": thread}}, context=memdesk.DeskContext(customer_id="C-2001"))
    ns = memdesk.memory_namespace("dataflow", "C-2001")
    for i in range(14):
        memdesk.remember(store, ns, f"note_{i:02d}", "note", "desk note")
    memdesk.remember(store, memdesk.memory_namespace("dataflow", "C-2099"), "contact_channel", "call", "stated")
    receipt = forget(store, saver, "dataflow", "C-2001", ["C-2001-ticket-1", "C-2001-ticket-2"])
    assert receipt["store_items_deleted"] == 15 and receipt["store_items_left"] == 0
    assert receipt["threads_deleted"] == ["C-2001-ticket-1", "C-2001-ticket-2"] and receipt["at"]
    assert receipt["threads_left"] == []
    assert saver.get_tuple({"configurable": {"thread_id": "C-2001-ticket-1"}}) is None
    assert store.get(memdesk.memory_namespace("dataflow", "C-2099"), "contact_channel") is not None


@pytest.mark.parametrize("which", ["module", "lab"])
def test_the_receipt_names_a_thread_that_survives(run_lab, tmp_path, monkeypatch, which):
    """The receipt reads the checkpointer back: a thread whose delete did not happen is left, not deleted."""
    lab, _ = run_lab()
    forget = memdesk.forget_customer if which == "module" else lab["forget_customer"]
    store = InMemoryStore()
    saver = SqliteSaver(sqlite3.connect(str(tmp_path / "c.db"), check_same_thread=False))
    desk = memdesk.build_memory_desk(MemoryCustomer(), checkpointer=saver, store=store)
    threads = ["C-2001-ticket-1", "C-2001-ticket-2"]
    for thread in threads:
        desk.invoke({"messages": [("user", "Please email me.")]}, {"configurable": {"thread_id": thread}}, context=memdesk.DeskContext(customer_id="C-2001"))
    real_delete = saver.delete_thread
    monkeypatch.setattr(saver, "delete_thread", lambda thread_id: None if thread_id == threads[1] else real_delete(thread_id))
    receipt = forget(store, saver, "dataflow", "C-2001", threads)
    assert saver.get_tuple({"configurable": {"thread_id": threads[1]}}) is not None
    assert receipt["threads_deleted"] == [threads[0]]
    assert receipt["threads_left"] == [threads[1]]


def test_the_lab_forgets_completely_and_the_files_say_so(run_lab):
    _, out = run_lab()
    assert value(out, "items") == 15 and value(out, "one_search_returns") == 10
    assert "one_call_forget_deleted 10 left 5" in out
    assert "thread_still_has_email True" in out
    receipt = value(out, "receipt")
    assert receipt["store_items_deleted"] == 15 and receipt["store_items_left"] == 0
    assert receipt["threads_deleted"] == ["C-2001-ticket-1", "C-2001-ticket-2"] and receipt["threads_left"] == []
    assert value(out, "items_left") == 0 and value(out, "thread_rows_left") == []
    assert "C-2099_kept True C-2099_thread_kept True" in out and "other_company_kept True" in out
    last = "bytes_found_after_vacuum" if any(line.startswith("bytes_found_after_vacuum") for line in out) else "bytes_found_after_forget"
    files = value(out, last)
    assert set(files) >= {"store.db", "checkpoints.db"}
    assert all(v == {"email": 0, "drawer": 0} for v in files.values()), files
    assert any(line.startswith("postgres skipped: DATAFLOW_PG_URL is not set") for line in out)


def test_the_break_leaves_five_items_and_the_thread(run_lab, tmp_path):
    copy = lab_copy(LAB, tmp_path, LOOP, ONE_PASS)
    _, out = run_lab(copy)
    receipt = value(out, "receipt")
    assert receipt["store_items_deleted"] == 10 and receipt["store_items_left"] == 5
    assert value(out, "thread_rows_left") == ["C-2001-ticket-1", "C-2001-ticket-2"]
    # The receipt says what the checkpointer says: no thread gone, both left.
    assert receipt["threads_deleted"] == [] and receipt["threads_left"] == ["C-2001-ticket-1", "C-2001-ticket-2"]
