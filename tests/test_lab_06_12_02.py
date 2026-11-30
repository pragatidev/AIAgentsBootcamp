"""Lab 06.12.02 (27.2): on_new_ticket and watch_once typed by the student; one thread id for every file as the break.
The SQLite file and the drop folder are moved to tmp_path, so nothing is written into the repo. The desk's classifier
is scripted (tests/fixtures/arch_r3.py): refund when the ticket asks for one, lookup otherwise."""

import json
import re
import runpy
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

import config
from dataflow.ambient import watcher
from dataflow.graphs.v4_hitl import build_v4_hitl
from tests.fixtures.arch_r3 import desk_model
from tests.fixtures.lab_copy import lab_copy

LAB = Path(__file__).resolve().parents[1] / "labs" / "06_12_02_wake_on_ticket_file.py"
THREAD_LINE = '    thread_id = str(row.get("ticket_id") or Path(path).stem)\n'
ASK = "Approve this refund of 49.0 on order DF-1001?"


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    db = tmp_path / "data" / "ambient.sqlite"
    db.parent.mkdir(parents=True)
    monkeypatch.setattr(watcher, "AMBIENT_DB", db)
    monkeypatch.delenv("DATAFLOW_REFUNDS_PATH", raising=False)
    model = desk_model()
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return db, model


def test_one_finishes_one_parks_and_a_fresh_saver_still_sees_the_park(scripted, capsys):
    db, model = scripted
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None" and out[1:3] == ["langchain-core 1.6.2", "langgraph 1.2.11"]
    assert "drop folder " + (db.parent / "inbox_drop").as_posix() in out
    assert "files dropped ['T-3001.json', 'T-3002.json']" in out
    assert "thread T-3001 | parked | asks: " + ASK in out
    assert [line for line in out if line.startswith("thread T-3002 | finished | reply: looked up DF-1002.")]
    assert "fresh saver on the same file finds threads ['T-3001', 'T-3002']" in out
    assert "   thread T-3001 | parked | asks: " + ASK in out
    assert "parked runs the fresh saver found 1" in out
    assert re.fullmatch(r"bill calls=2 tokens_in=200 tokens_out=20 seconds=\d+\.\d", out[-1])
    assert model.calls == 2


def test_typed_trigger_matches_the_package(scripted, tmp_path, capsys):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    capsys.readouterr()
    folder = tmp_path / "drop2"
    folder.mkdir()
    for ticket_id, text in (("T-3001", "I want to return DF-1001. Can I get a refund?"), ("T-3002", "Where is order DF-1002?")):
        (folder / f"{ticket_id}.json").write_text(json.dumps({"ticket_id": ticket_id, "text": text}), encoding="utf-8")
    mine = lab["watch_once"](folder, build_v4_hitl(checkpointer=InMemorySaver(), model=desk_model()))
    package = watcher.watch(folder, build_v4_hitl(checkpointer=InMemorySaver(), model=desk_model()), once=True)
    assert sorted(mine, key=lambda r: r["thread_id"]) == sorted(package, key=lambda r: r["thread_id"])
    assert [r["parked"] for r in mine] == [True, False]


def test_break_one_thread_drops_the_parked_refund(scripted, tmp_path, capsys):
    broken = lab_copy(LAB, tmp_path, THREAD_LINE, '    thread_id = "inbox"\n')
    runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert "thread inbox | parked | asks: " + ASK in out  # T-3001 parks on the shared thread
    assert [line for line in out if line.startswith("thread inbox | finished | reply: looked up DF-1002.")]
    assert "fresh saver on the same file finds threads ['inbox']" in out
    assert "parked runs the fresh saver found 0" in out  # the refund request is gone, and nothing said so
