"""POST /chat parks a refund where someone can approve it: the door's own refund graph and saver.

The thin page's park used to live in an InMemorySaver made inside the request, with no
thread id sent back, so nobody could ever approve it. No live model: the suite's scripted
models stand in.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dataflow.serve import app as serve
from dataflow.tools import refund as refund_mod

REFUND = "Please refund order DF-1001. The desk lamp is unused."
REVIEW = str(Path(__file__).resolve().parents[1] / "dataflow" / "ui" / "pages" / "review.py")


def events(response) -> list[dict]:
    return [json.loads(part.strip()[5:]) for part in response.text.split("\n\n") if part.strip().startswith("data:")]


@pytest.fixture
def door(tmp_path, monkeypatch):
    import config
    from dataflow.ops import tracer as tracer_mod
    from tests.fixtures.fake_model import FakeChatModel

    for name in ("DATAFLOW_UI_MODEL", "DATAFLOW_API_KEYS", "DATAFLOW_SKIP_INTERRUPT", "DATAFLOW_FORGET_THREADS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATAFLOW_CHECKPOINTER", "sqlite")
    monkeypatch.setenv("DATAFLOW_SQLITE_PATH", str(tmp_path / "shared.sqlite"))
    ledger = tmp_path / "refunds.jsonl"
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(ledger))
    monkeypatch.setattr(refund_mod, "REFUNDS_PATH", ledger)
    monkeypatch.setenv("DATAFLOW_HTTP_LOG", str(tmp_path / "http.jsonl"))
    monkeypatch.setattr(tracer_mod, "TRACES_DIR", tmp_path / "traces")
    monkeypatch.setattr(config, "get_chat_model", lambda *a, **k: FakeChatModel(route="refund"))
    serve.reset_runtime()
    from fastapi.testclient import TestClient

    with TestClient(serve.app) as client:
        yield client
    serve.reset_runtime()


def park_on_chat(client) -> str:
    response = client.post("/chat", json={"question": REFUND})
    assert response.status_code == 200
    parked = [e for e in events(response) if e.get("parked")]
    assert len(parked) == 1
    assert parked[0]["thread_id"].startswith("df-")
    assert set(parked[0]) == {"parked", "thread_id"}
    return parked[0]["thread_id"]


def test_chat_sends_the_thread_id_and_post_run_approves_it(door):
    tid = park_on_chat(door)
    assert refund_mod.read_refunds() == []
    done = door.post("/run", json={"thread_id": tid, "resume": "approve"})
    assert done.status_code == 200
    assert done.json()["reply"] == "Refund issued for order DF-1001. Amount: 49.0."
    assert len(refund_mod.read_refunds()) == 1


def test_the_review_page_on_the_same_store_approves_it_with_the_reviewers_name(door, monkeypatch):
    from dataflow.ui import desk_core
    from tests.fixtures.screen_model import ScreenModel

    tid = park_on_chat(door)
    monkeypatch.setattr(desk_core, "get_chat_model", lambda: ScreenModel())
    st.cache_resource.clear()
    try:
        at = AppTest.from_file(REVIEW, default_timeout=60)
        at.run()
        at.sidebar.text_input[0].set_value("reviewer-1").run()
        assert "1 waiting" in [m.value for m in at.markdown]
        at.button(key="ok-" + tid).click().run()
        assert [s.value for s in at.success] == [f"{tid}: Refund issued for order DF-1001. Amount: 49.0."]
    finally:
        st.cache_resource.clear()
    rows = refund_mod.read_refunds()
    assert len(rows) == 1 and rows[0]["actor"] == "reviewer-1"


def test_the_fixture_chat_is_unchanged(door, monkeypatch):
    monkeypatch.setenv("DATAFLOW_UI_MODEL", "fixture")
    parked = [e for e in events(door.post("/chat", json={"question": REFUND})) if e.get("parked")]
    assert len(parked) == 1 and parked[0]["thread_id"] == ""
    assert set(parked[0]) == {"parked", "thread_id"}


def test_the_parked_event_sends_the_reference_and_the_flag_not_the_reviewers_card(door):
    """The customer's browser gets the reference and the flag. The card (the action, the order,
    the amount, the reviewer's question) stays on the door, where POST /run reads it."""
    response = door.post("/chat", json={"question": REFUND})
    parked = [e for e in events(response) if e.get("parked")]
    assert parked == [{"parked": True, "thread_id": parked[0]["thread_id"]}]
    for card_word in ('"payload"', '"question"', '"action"', '"order_id"', '"amount"'):
        assert card_word not in response.text
    held = door.post("/run", json={"thread_id": parked[0]["thread_id"]}).json()
    assert held["parked"] is True
    assert held["payload"]["order_id"] == "DF-1001" and held["payload"]["amount"] == 49.0
    assert held["payload"]["question"]


def test_the_thin_page_shows_the_reference():
    assert "'parked. Your reference is ' + payload.thread_id" in serve.PAGE_HTML
