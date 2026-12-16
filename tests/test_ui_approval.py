"""The reviewer's page (dataflow/ui/pages/review.py), driven by Streamlit's AppTest.

No browser and no live model: refunds are parked on a SQLite store in tmp_path by the
refund desk on the suite's scripted screen model, then the page lists and decides them.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dataflow.tools import refund as refund_mod
from dataflow.ui import desk_core
from tests.fixtures.screen_model import ScreenModel

ROOT = Path(__file__).resolve().parents[1]
REVIEW = str(ROOT / "dataflow" / "ui" / "pages" / "review.py")
CUSTOMER = str(ROOT / "dataflow" / "ui" / "streamlit_desk.py")
REFUND = "Please refund order DF-1001, the lamp is unused"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_SQLITE_PATH", str(tmp_path / "screen.sqlite"))
    monkeypatch.delenv("DATAFLOW_CHECKPOINTER", raising=False)
    monkeypatch.delenv("DATAFLOW_UI_NO_REVIEWER", raising=False)
    ledger = tmp_path / "refunds.jsonl"
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(ledger))
    monkeypatch.setattr(refund_mod, "REFUNDS_PATH", ledger)
    monkeypatch.setattr(desk_core, "get_chat_model", lambda: ScreenModel())
    st.cache_resource.clear()
    yield tmp_path
    st.cache_resource.clear()


def park(ticket: str = REFUND) -> str:
    """Park one refund on the page's own store, the way the customer's page does."""
    _, _, desk = desk_core.shared_desks()
    ref = desk_core.new_ticket_id()
    list(desk_core.stream_refund(desk, ticket, ref))
    assert desk_core.ticket_status(desk, ref)["state"] == "waiting"
    return ref


def review_page(name: str = "reviewer-1") -> AppTest:
    at = AppTest.from_file(REVIEW, default_timeout=60)
    at.run()
    if name:
        at.sidebar.text_input[0].set_value(name).run()
    assert not at.exception
    return at


def test_the_page_lists_a_parked_refund_with_its_card(store):
    ref = park()
    at = review_page()
    assert "1 waiting" in [m.value for m in at.markdown]
    said = " ".join(m.value for m in at.markdown)
    assert "**DF-1001**, a refund of 49.0" in said and ref in said
    assert "Customer wrote: " + REFUND in said
    assert "Policy the desk found: " in said
    assert "Approve this refund of 49.0 on order DF-1001?" in said


def test_approve_writes_one_row_naming_the_reviewer(store):
    ref = park()
    at = review_page("reviewer-1")
    at.button(key="ok-" + ref).click().run()
    assert [s.value for s in at.success] == [f"{ref}: Refund issued for order DF-1001. Amount: 49.0."]
    assert "0 waiting" in [m.value for m in at.markdown]
    rows = refund_mod.read_refunds()
    assert len(rows) == 1
    assert rows[0]["order_id"] == "DF-1001" and rows[0]["actor"] == "reviewer-1"


def test_buttons_wait_for_a_name_and_reject_waits_for_a_reason(store):
    ref = park()
    at = review_page(name="")
    assert at.button(key="ok-" + ref).disabled and at.button(key="no-" + ref).disabled
    at.sidebar.text_input[0].set_value("reviewer-1").run()
    assert not at.button(key="ok-" + ref).disabled
    assert at.button(key="no-" + ref).disabled


def test_reject_with_a_reason_writes_no_row(store):
    ref = park()
    at = review_page()
    at.text_input(key="why-" + ref).set_value("lamp was used").run()
    at.button(key="no-" + ref).click().run()
    assert [s.value for s in at.success] == [f"{ref}: Refund declined for order DF-1001. Reason: lamp was used"]
    assert refund_mod.read_refunds() == []


def test_approve_on_a_refund_no_longer_waiting_writes_none(store):
    ref = park()
    first, second = review_page("reviewer-1"), review_page("reviewer-2")
    first.button(key="ok-" + ref).click().run()
    second.button(key="ok-" + ref).click().run()  # a tab that still showed the row
    assert len(refund_mod.read_refunds()) == 1
    assert "0 waiting" in [m.value for m in second.markdown]
    _, _, desk = desk_core.shared_desks()
    assert desk_core.decide(desk, ref, "approve", "reviewer-2") == {"thread_id": ref, "acted": False, "reply": ""}
    assert len(refund_mod.read_refunds()) == 1


def test_no_reviewer_flag_writes_a_row_with_no_actor(store, monkeypatch):
    monkeypatch.setenv("DATAFLOW_UI_NO_REVIEWER", "1")
    ref = park()
    at = review_page("reviewer-1")
    at.button(key="ok-" + ref).click().run()
    rows = refund_mod.read_refunds()
    assert len(rows) == 1 and "actor" not in rows[0]


def test_a_refund_parked_before_a_restart_is_still_listed(store):
    ref = park()
    st.cache_resource.clear()  # what a restart does to the page server's desks and connection
    at = review_page()
    assert "1 waiting" in [m.value for m in at.markdown]
    assert at.button(key="ok-" + ref)


def test_the_customers_page_shows_the_answer_after_approval(store):
    ref = park()
    review_page("reviewer-1").button(key="ok-" + ref).click().run()
    customer = AppTest.from_file(CUSTOMER, default_timeout=60)
    customer.query_params["ref"] = ref
    customer.run()
    assert [m.markdown[0].value for m in customer.chat_message] == ["Refund issued for order DF-1001. Amount: 49.0."]
    assert "ref" not in customer.query_params
