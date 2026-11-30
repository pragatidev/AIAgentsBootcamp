"""The nightly graph's server build (ARCH-R4). On `langgraph dev`, the Agent Server loads `graph` from
dataflow/graphs/v8_nightly.py (compiled with for_server=True, so the v4 desk inside the worker has no checkpointer)
and runs a copy of it with the server's own saver (langgraph_api's get_graph: graph.copy(update={"checkpointer": ...})).
ARCH-R3's capture 034 showed that run failing with ValueError: No checkpointer set, raised in _parked_from_result by
the ticket that finishes. Here the same build runs offline: a scripted classifier, a day of two tickets (a refund that
parks and a lookup that finishes), tickets, reports and refunds moved to tmp_path."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from dataflow.graphs import v8_nightly
from dataflow.graphs.v4_hitl import build_v4_hitl
from dataflow.tools import refund as refund_mod
from tests.fixtures.arch_r3 import busy_day, desk_model

DATE = "2026-08-20"
REFUND = "Order DF-1001: I want a refund."
LOOKUP = "Where is order DF-1002?"


@pytest.fixture
def day(tmp_path, monkeypatch):
    rows = busy_day(tmp_path / "tickets.jsonl", date=DATE, n=2)  # T-9000 a refund, T-9001 a lookup
    monkeypatch.setattr(v8_nightly, "TICKETS_PATH", tmp_path / "tickets.jsonl")
    monkeypatch.setattr(v8_nightly, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(refund_mod, "REFUNDS_PATH", tmp_path / "refunds.jsonl")
    monkeypatch.delenv("DATAFLOW_REFUNDS_PATH", raising=False)
    return rows


def as_the_server_runs_it(model):
    """The server build, copied with a saver the way the Agent Server does before a run."""
    built = v8_nightly.build_v8_nightly(model=model, for_server=True)
    assert built.checkpointer is None
    return built.copy(update={"checkpointer": InMemorySaver(), "store": None})


def test_server_build_runs_a_day_with_a_ticket_that_finishes(day, tmp_path):
    model = desk_model()
    graph = as_the_server_runs_it(model)
    out = graph.invoke({"date": DATE}, {"configurable": {"thread_id": "nightly-" + DATE}})
    assert out["report"].splitlines()[:6] == ["# Nightly triage " + DATE, "", "tickets: 2", "answered: 1", "parked: 1",
                                              "skipped: 0"]
    assert [(r["ticket_id"], r["parked"]) for r in out["results"]] == [("T-9001", False)]
    assert out["results"][0]["reply"].startswith("looked up DF-1002.")
    assert [(r["ticket_id"], r["thread_id"]) for r in out["parked"]] == [("T-9000", "nightly-" + DATE + "-T-9000")]
    assert (tmp_path / "reports" / ("nightly-" + DATE + ".md")).read_text(encoding="utf-8") == out["report"]
    assert model.calls == 2
    assert not (tmp_path / "refunds.jsonl").exists()  # the refund parked; nothing was written


def test_server_desk_finished_ticket_needs_no_saver(day):
    desk = build_v4_hitl(model=desk_model(), for_server=True)
    assert desk.checkpointer is None
    finished = desk.invoke({"ticket": LOOKUP}, {"configurable": {"thread_id": "t-lookup"}})
    assert "__interrupt__" not in finished
    assert v8_nightly._parked_from_result(finished, desk, "t-lookup") is False
    parked = desk.invoke({"ticket": REFUND}, {"configurable": {"thread_id": "t-refund"}})
    assert v8_nightly._parked_from_result(parked, desk, "t-refund") is True


def test_desk_with_a_saver_reads_its_state_as_before(day):
    """A desk with its own saver still asks the saver: a parked run is found even when the result is not consulted."""
    desk = build_v4_hitl(checkpointer=InMemorySaver(), model=desk_model())
    desk.invoke({"ticket": REFUND}, {"configurable": {"thread_id": "t-refund"}})
    assert v8_nightly._parked_from_result({}, desk, "t-refund") is True
    finished = desk.invoke({"ticket": LOOKUP}, {"configurable": {"thread_id": "t-lookup"}})
    assert v8_nightly._parked_from_result(finished, desk, "t-lookup") is False
