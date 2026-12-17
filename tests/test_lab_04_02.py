"""Lab 04.02, memory_ns and save_contact_preference typed by the student, on the create_agent desk.

A scripted model stands in for the real one here, and only here (tests/fixtures/memory_model.py).
"""

import runpy
from pathlib import Path

import pytest

import config
from dataflow.memory.desk import memory_namespace
from tests.fixtures.lab_copy import lab_copy
from tests.fixtures.memory_model import MemoryCustomer

LAB = Path(__file__).resolve().parents[1] / "labs" / "04_02_thread_and_store.py"


@pytest.fixture
def run_lab(monkeypatch, capsys):
    def run(path: Path = LAB, model: MemoryCustomer | None = None):
        chat = model or MemoryCustomer()
        monkeypatch.setattr(config, "get_chat_model", lambda **kw: chat)
        lab = runpy.run_path(str(path), run_name="__main__")
        return lab, capsys.readouterr().out.splitlines()

    return run


def test_memory_ns_matches_the_desk(run_lab):
    lab, _ = run_lab()
    for customer in ("C-2001", "C-2099"):
        assert lab["memory_ns"](customer) == memory_namespace("dataflow", customer)


def test_the_store_holds_one_fact_and_only_its_customer_reads_it(run_lab):
    lab, out = run_lab()
    items = lab["store"].search(("tenants",), limit=20)
    assert [(i.namespace, i.key, i.value["value"]) for i in items] == [
        (("tenants", "dataflow", "customers", "C-2001"), "contact_channel", "email")
    ]
    assert {"source", "written_at"} <= set(items[0].value)
    instructions = [line for line in out if line.strip().startswith("instructions_end")]
    assert len(instructions) == 4
    assert "Saved preference: contact by email." in instructions[2]
    assert "Saved preference" not in instructions[3]
    assert any("The first thing you asked was: Please always email me" in line for line in out)
    assert "store_c None" in out
    assert "threads ['ticket-A', 'ticket-B', 'ticket-C']" in out


def test_the_break_lets_the_model_choose_the_drawer(run_lab, tmp_path):
    copy = lab_copy(
        LAB,
        tmp_path,
        "def save_contact_preference(channel: Literal[\"email\", \"call\"], runtime: ToolRuntime[DeskContext]) -> str:",
        "def save_contact_preference(channel: Literal[\"email\", \"call\"], customer_id: str, runtime: ToolRuntime[DeskContext]) -> str:",
    )
    copy = lab_copy(copy, tmp_path, "memory_ns(runtime.context.customer_id)", "memory_ns(customer_id)")
    lab, out = run_lab(copy, MemoryCustomer(write_for="C-2099"))
    store = lab["store"]
    # C-2001 asked to be emailed; the model named C-2099, and the broken tool wrote into C-2099's drawer.
    assert store.get(memory_namespace("dataflow", "C-2099"), "contact_channel") is not None
    assert store.get(memory_namespace("dataflow", "C-2001"), "contact_channel") is None
    assert "store_c None" not in out
