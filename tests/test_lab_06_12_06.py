"""Lab 06.12.06 (27.5): fan and mark_skipped typed by the student; [:CAP] deleted as the break. tickets.jsonl, the
reports folder, the SQLite file and the refunds file are moved to tmp_path; the busiest day is 25 tickets, every fifth a
refund request. The desk's classifier is scripted (tests/fixtures/arch_r3.py), and the local server check is made to
find no server, so the schedule cell prints how to start one."""

import re
import runpy
import urllib.request
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

import config
from dataflow.ambient import watcher
from dataflow.graphs import v8_nightly
from dataflow.tools import refund as refund_mod
from tests.fixtures.arch_r3 import busy_day, desk_model
from tests.fixtures.lab_copy import lab_copy

LAB = Path(__file__).resolve().parents[1] / "labs" / "06_12_06_nightly_triage.py"
FAN_LINE = "        for row in tickets[:CAP]\n"


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    busy_day(data / "tickets.jsonl")
    monkeypatch.setattr(v8_nightly, "TICKETS_PATH", data / "tickets.jsonl")
    monkeypatch.setattr(v8_nightly, "REPORTS_DIR", data / "reports")
    monkeypatch.setattr(watcher, "AMBIENT_DB", data / "ambient.sqlite")
    monkeypatch.setattr(refund_mod, "REFUNDS_PATH", data / "refunds.jsonl")
    monkeypatch.delenv("DATAFLOW_REFUNDS_PATH", raising=False)

    def no_server(*args, **kwargs):
        raise OSError("no server in the test")

    monkeypatch.setattr(urllib.request, "urlopen", no_server)
    model = desk_model()
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return data, model


def _report(out):
    start = out.index("report nightly-2026-08-20.md")
    return [line.strip() for line in out[start + 1:start + 8]]


def test_twenty_run_five_are_skipped_and_the_refunds_wait_in_the_inbox(scripted, capsys):
    data, model = scripted
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None"
    assert "busiest date 2026-08-20 | 25 tickets (ties broken toward a date with a refund ticket, so the inbox has a row)" in out
    assert "cap 20" in out
    assert "run_now True" in out and [line for line in out if line.startswith("would_fire_at ")]
    assert _report(out)[:6] == ["# Nightly triage 2026-08-20", "", "tickets: 25", "answered: 16", "parked: 4", "skipped: 5"]
    assert "workers ran 20 | skipped 5" in out
    assert "inbox rows 4" in out
    assert "   row nightly-2026-08-20-T-9000 | Approve this refund of 49.0 on order DF-1001?" in out
    assert "a big day, checked without running it: 25 tickets | fan sends 20 | marked skipped 5" in out
    assert [line for line in out if line.startswith("no langgraph dev server at http://127.0.0.1:2024")]
    assert "hosted cron (needs a LangSmith Deployment; shown as code, not run):" in out
    assert re.fullmatch(r"bill calls=20 tokens_in=2000 tokens_out=200 seconds=\d+\.\d", out[-1])
    assert model.calls == 20
    assert (data / "reports" / "nightly-2026-08-20.md").is_file()


def test_typed_fan_and_skips_match_the_package(scripted, capsys):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    capsys.readouterr()
    rows = busy_day(Path(v8_nightly.TICKETS_PATH))
    state = {"date": "2026-08-20", "tickets": rows}
    package = v8_nightly.build_v8_nightly(checkpointer=InMemorySaver(), model=desk_model(), max_workers=20)
    spec = package.builder.branches["load_day"]["fan"]
    package_fan = spec.path.func
    package_skip = package.builder.nodes["mark_skipped"].runnable.func
    mine = [(s.node, s.arg) for s in lab["fan"](state)]
    assert mine == [(s.node, s.arg) for s in package_fan(state)] and len(mine) == 20
    assert lab["mark_skipped"](state) == package_skip(state) and len(lab["mark_skipped"](state)["results"]) == 5
    assert lab["mark_skipped"]({"tickets": rows[:20]}) == package_skip({"tickets": rows[:20]}) == {}


def test_break_no_cap_sends_every_ticket(scripted, tmp_path, capsys):
    data, model = scripted
    broken = lab_copy(LAB, tmp_path, FAN_LINE, "        for row in tickets\n")
    runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert _report(out)[2:6] == ["tickets: 25", "answered: 20", "parked: 5", "skipped: 5"]  # 30 outcomes for 25 tickets
    assert "workers ran 25 | skipped 5" in out
    assert "a big day, checked without running it: 25 tickets | fan sends 25 | marked skipped 5" in out
    assert re.fullmatch(r"bill calls=25 tokens_in=2500 tokens_out=250 seconds=\d+\.\d", out[-1])
