"""The customer's page: ask the DataFlow desk in a browser and watch it work.

Run it from the repo root:   streamlit run dataflow/ui/streamlit_desk.py
The same command serves the reviewer's page at /review (dataflow/ui/pages/review.py).
The two pages share one store and nothing else; neither links to the other.

A question goes to the agentic RAG desk: one progress line per step as it
finishes, the answer as the model writes it, then its sources. A refund goes to
the refund desk on its own thread id. When the desk parks it, the customer is
told a person is reviewing it and given the reference, never the reviewer's
question. The reference stays in the page's address, so a reload asks the
checkpointer again.

Break flags, one failure each (set one, run the page, then unset it):
  DATAFLOW_UI_ALL_TOKENS=1     every node's tokens reach the bubble, not only the writer's
  DATAFLOW_UI_SESSION_SAVER=1  refunds park in this browser session's memory, not the checkpointer
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
from langgraph.checkpoint.memory import InMemorySaver

from dataflow.ui.desk_core import (
    WAITING_LINE,
    looks_like_refund,
    new_ticket_id,
    refund_desk,
    shared_desks,
    store_name,
    stream_answer,
    stream_refund,
    ticket_status,
)


def refund_desk_for(shared_refund_desk):
    if os.environ.get("DATAFLOW_UI_SESSION_SAVER", "").strip() == "1":  # BREAK
        st.sidebar.caption("Store: this browser session's memory")
        if "session_desk" not in st.session_state:
            st.session_state.session_desk = refund_desk(InMemorySaver())
        return st.session_state.session_desk
    st.sidebar.caption("Store: " + store_name())
    return shared_refund_desk


def answer(rag, question: str) -> str:
    status = st.status("The desk is working", expanded=True)
    bubble = st.empty()
    text, final, sources = "", "", []
    for event in stream_answer(rag, question):
        if event[0] == "step":
            status.write(f"{event[1]} done at {event[2]} s")
        elif event[0] == "token":
            text += event[1]
            bubble.markdown(text)
        else:
            _, final, sources = event
    status.update(label="Done", state="complete", expanded=False)
    shown = text or final  # a lookup or a refusal is written by code and arrives whole
    bubble.markdown(shown)
    for source in sources:
        st.caption("Source: " + source)
    return shown


def refund(desk, ticket: str) -> str:
    thread_id = new_ticket_id()
    with st.status("The desk is working", expanded=True) as status:
        for _, node, seconds in stream_refund(desk, ticket, thread_id):
            status.write(f"{node} done at {seconds} s")
        status.update(label="Done", state="complete", expanded=False)
    now = ticket_status(desk, thread_id)
    if now["state"] == "waiting":
        st.query_params["ref"] = st.query_params.get_all("ref") + [thread_id]
        line = WAITING_LINE.format(ref=thread_id)
    else:
        line = now.get("reply") or ""
    st.markdown(line)
    return line


def check_waiting(desk) -> None:
    """Ask the checkpointer about every reference in the page's address."""
    refs = st.query_params.get_all("ref")
    still = []
    for ref in refs:
        now = ticket_status(desk, ref)
        if now["state"] == "waiting":
            still.append(ref)
        elif now["state"] == "done":
            st.session_state.history.append(("assistant", now["reply"]))
            st.chat_message("assistant").markdown(now["reply"])
        else:
            st.warning(f"No record of {ref} in this page's store.")
    if still != refs:
        st.query_params["ref"] = still
    if still:
        st.caption("Waiting on a reviewer: " + ", ".join(still))
        st.button("Check for an answer")


def customer_page() -> None:
    st.title("Ask the DataFlow desk")
    _, rag, shared_refund_desk = shared_desks()
    desk = refund_desk_for(shared_refund_desk)
    st.session_state.setdefault("history", [])
    for role, text in st.session_state.history:
        st.chat_message(role).markdown(text)
    question = st.chat_input("Ask the desk")
    if question:
        st.session_state.history.append(("user", question))
        st.chat_message("user").markdown(question)
        with st.chat_message("assistant"):
            reply = refund(desk, question) if looks_like_refund(question) else answer(rag, question)
        st.session_state.history.append(("assistant", reply))
    check_waiting(desk)


st.set_page_config(page_title="DataFlow desk")
pages = [
    st.Page(customer_page, title="Ask the desk", default=True),
    st.Page("pages/review.py", title="Review refunds", url_path="review"),
]
st.navigation(pages, position="hidden").run()  # no menu: each person opens their own address
