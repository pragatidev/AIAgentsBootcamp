"""Lab 06.12.04 (27.4): list_parked and resolve typed by the student; the newest parked row in place of the named thread
as the break. The SQLite file, the drop folder and the refunds file are moved to tmp_path. The desk's classifier is
scripted (tests/fixtures/arch_r3.py): refund when the ticket asks for one, lookup otherwise."""

import json
import re
import runpy
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

import config
from dataflow.ambient import inbox as inbox_mod
from dataflow.ambient import watcher
from dataflow.graphs.v4_hitl import build_v4_hitl
from dataflow.tools import refund as refund_mod
from tests.fixtures.arch_r3 import desk_model
from tests.fixtures.lab_copy import lab_copy

LAB = Path(__file__).resolve().parents[1] / "labs" / "06_12_04_inbox_resolve.py"
CONFIG_LINE = '    config = {"configurable": {"thread_id": thread_id}}\n'
BROKEN_LINE = '    config = {"configurable": {"thread_id": list_parked(graph.checkpointer, graph)[-1]["thread_id"]}}\n'


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    db = tmp_path / "data" / "ambient.sqlite"
    db.parent.mkdir(parents=True)
    monkeypatch.setattr(watcher, "AMBIENT_DB", db)
    monkeypatch.setattr(refund_mod, "REFUNDS_PATH", tmp_path / "data" / "refunds.jsonl")
    monkeypatch.delenv("DATAFLOW_REFUNDS_PATH", raising=False)
    model = desk_model()
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return db, model


def test_two_rows_resolved_by_name_and_the_refund_row_names_the_reviewer(scripted, tmp_path, capsys):
    db, model = scripted
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None"
    assert ["thread T-3001 | parked", "thread T-3002 | finished", "thread T-3009 | parked"] == [l for l in out if l.startswith("thread ")]
    assert "inbox rows 2" in out
    rows = [line for line in out if line.startswith("   row ")]
    assert rows == ["   row T-3001 | order DF-1001 | Approve this refund of 49.0 on order DF-1001?",
                    "   row T-3009 | order DF-1009 | Approve this refund of 89.0 on order DF-1009?"]
    assert "resolve T-3001 approve as reviewer-anna | row's order DF-1001 | refund touched DF-1001 | match True" in out
    assert "resolve T-3009 reject as reviewer-anna | row's order DF-1009 | refund touched DF-1009 | match True" in out
    assert "inbox rows after 0" in out
    written = [json.loads(line) for line in (tmp_path / "data" / "refunds.jsonl").read_text(encoding="utf-8").splitlines()]
    assert written == [{"refunded": True, "order_id": "DF-1001", "amount": 49.0, "reason": "reviewer approved", "actor": "reviewer-anna"}]
    assert re.fullmatch(r"bill calls=3 tokens_in=300 tokens_out=30 seconds=\d+\.\d", out[-1])
    assert model.calls == 3


def _desk_with_two_parked(tmp_path, name):
    folder = tmp_path / name
    folder.mkdir()
    for ticket_id, text in (("T-1", "Refund DF-1001 please, I want a refund."), ("T-2", "Where is order DF-1002?"),
                            ("T-3", "DF-1009 arrived damaged, I want a refund.")):
        (folder / f"{ticket_id}.json").write_text(json.dumps({"ticket_id": ticket_id, "text": text}), encoding="utf-8")
    saver = InMemorySaver()
    desk = build_v4_hitl(checkpointer=saver, model=desk_model())
    watcher.watch(folder, desk, once=True)
    return saver, desk


def test_typed_inbox_matches_the_package(scripted, tmp_path, capsys):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    capsys.readouterr()
    saver_a, desk_a = _desk_with_two_parked(tmp_path, "a")
    saver_b, desk_b = _desk_with_two_parked(tmp_path, "b")
    mine, package = lab["list_parked"](saver_a, desk_a), inbox_mod.list_parked(saver_b, desk_b)
    assert [(r["thread_id"], r["ticket"], r["payload"]) for r in mine] == [(r["thread_id"], r["ticket"], r["payload"]) for r in package]
    assert [r["thread_id"] for r in mine] == ["T-1", "T-3"]
    a = lab["resolve"](desk_a, "T-3", "approve", "reviewer-anna")
    b = inbox_mod.resolve(desk_b, "T-3", "approve", actor="reviewer-anna")
    for key in ("thread_id", "actor", "reply", "decision"):
        assert a[key] == b[key], key
    assert a["refund"]["actor"] == "reviewer-anna" and "actor" not in b["refund"]  # the context is this lab's addition
    assert {k: v for k, v in a["refund"].items() if k != "actor"} == b["refund"]
    assert [r["thread_id"] for r in lab["list_parked"](saver_a, desk_a)] == ["T-1"]


def test_break_the_newest_row_resumes_and_both_decisions_land_on_the_wrong_order(scripted, tmp_path, capsys):
    broken = lab_copy(LAB, tmp_path, CONFIG_LINE, BROKEN_LINE)
    runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert "resolve T-3001 approve as reviewer-anna | row's order DF-1001 | refund touched DF-1009 | match False" in out
    assert "resolve T-3009 reject as reviewer-anna | row's order DF-1009 | refund touched DF-1001 | match False" in out
    written = [json.loads(line) for line in (tmp_path / "data" / "refunds.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(r["order_id"], r["refunded"], r.get("actor")) for r in written] == [("DF-1009", True, "reviewer-anna")]
