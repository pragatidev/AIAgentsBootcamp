"""The customer's page (dataflow/ui/streamlit_desk.py), driven by Streamlit's AppTest.

No browser and no live model: the suite's scripted screen model streams its tokens, the
retrieval is one known passage, and the store is a SQLite file in tmp_path.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import dataflow.graphs.rag_graph as rag_graph
from dataflow.tools import refund as refund_mod
from dataflow.ui import desk_core
from tests.fixtures.screen_model import ANSWER, POLICY_PASSAGE, ScreenModel

ROOT = Path(__file__).resolve().parents[1]
PAGE = str(ROOT / "dataflow" / "ui" / "streamlit_desk.py")
QUESTION = "What is your return window?"
REFUND = "Please refund order DF-1001, the lamp is unused"


@pytest.fixture
def screen(tmp_path, monkeypatch):
    """A fresh store, ledger and model for each test; the page's cached desks are dropped."""
    monkeypatch.setenv("DATAFLOW_SQLITE_PATH", str(tmp_path / "screen.sqlite"))
    monkeypatch.delenv("DATAFLOW_CHECKPOINTER", raising=False)
    monkeypatch.delenv("DATAFLOW_UI_ALL_TOKENS", raising=False)
    monkeypatch.delenv("DATAFLOW_UI_SESSION_SAVER", raising=False)
    ledger = tmp_path / "refunds.jsonl"
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(ledger))
    monkeypatch.setattr(refund_mod, "REFUNDS_PATH", ledger)
    monkeypatch.setattr(desk_core, "get_chat_model", lambda: ScreenModel())
    monkeypatch.setattr(rag_graph, "get_index", lambda *args, **kwargs: None)
    monkeypatch.setattr(rag_graph, "search", lambda index, question, k=3, folder=None: [dict(POLICY_PASSAGE)])
    st.cache_resource.clear()
    yield tmp_path
    st.cache_resource.clear()


def open_page(**query) -> AppTest:
    at = AppTest.from_file(PAGE, default_timeout=60)
    for key, value in query.items():
        at.query_params[key] = value
    at.run()
    assert not at.exception
    return at


def ask(at: AppTest, text: str) -> AppTest:
    at.chat_input[0].set_value(text).run()
    assert not at.exception
    return at


def ref_in(at: AppTest) -> str:
    """The reference in the page's address. Older Streamlit's AppTest gives every value back as a list."""
    value = at.query_params["ref"]
    return value[0] if isinstance(value, list) else value


def last_reply(at: AppTest):
    return at.chat_message[-1]


def test_status_lines_name_the_nodes_in_order(screen):
    at = ask(open_page(), QUESTION)
    lines = [m.value for m in at.status[0].markdown]
    assert [line.split(" done at ")[0] for line in lines] == ["route", "retrieve", "grade", "generate", "cite"]


def test_bubble_holds_only_the_writers_text(screen):
    at = ask(open_page(), QUESTION)
    bubble = last_reply(at).markdown[-1].value
    assert bubble == ANSWER
    assert '"label"' not in bubble and '"route"' not in bubble


def test_sources_render_under_the_answer(screen):
    at = ask(open_page(), QUESTION)
    assert [c.value for c in last_reply(at).caption] == ["Source: dataflow/wiki/return_policy.md"]


def test_all_tokens_flag_lets_the_graders_json_into_the_bubble(screen, monkeypatch):
    monkeypatch.setenv("DATAFLOW_UI_ALL_TOKENS", "1")
    at = ask(open_page(), QUESTION)
    bubble = last_reply(at).markdown[-1].value
    assert bubble.startswith('{"route": "retrieve"}{"label": "keep"')
    assert bubble.endswith(ANSWER)


def test_refund_shows_the_review_line_never_the_reviewers_question(screen):
    at = ask(open_page(), REFUND)
    said = [m.value for m in last_reply(at).markdown]
    ref = ref_in(at)
    assert said[-1] == desk_core.WAITING_LINE.format(ref=ref)
    assert not any("Approve this refund" in line for line in said)
    assert [b.label for b in at.button] == ["Check for an answer"]
    assert refund_mod.read_refunds() == []


def test_the_park_lives_in_the_checkpointer_file(screen):
    at = ask(open_page(), REFUND)
    ref = ref_in(at)
    store = desk_core.make_checkpointer()
    desk = desk_core.refund_desk(store, model=ScreenModel())
    status = desk_core.ticket_status(desk, ref)
    assert status["state"] == "waiting"
    assert status["payload"]["order_id"] == "DF-1001"


def test_a_reload_finds_the_reference_still_waiting(screen):
    ref = ref_in(ask(open_page(), REFUND))
    again = open_page(ref=ref)  # a new session: what a reload is
    assert [c.value for c in again.caption if c.value.startswith("Waiting")] == ["Waiting on a reviewer: " + ref]
    assert not again.warning


def test_session_saver_flag_loses_the_park_on_a_reload(screen, monkeypatch):
    monkeypatch.setenv("DATAFLOW_UI_SESSION_SAVER", "1")
    ref = ref_in(ask(open_page(), REFUND))
    again = open_page(ref=ref)
    assert [w.value for w in again.warning] == [f"No record of {ref} in this page's store."]
    assert [c.value for c in again.sidebar.caption] == ["Store: this browser session's memory"]
    store = desk_core.make_checkpointer()
    desk = desk_core.refund_desk(store, model=ScreenModel())
    assert desk_core.ticket_status(desk, ref)["state"] == "unknown"
