"""The reviewer's page: every parked refund as a card, approved or rejected by its own thread id.

Open it on the same server as the customer's page:
    streamlit run dataflow/ui/streamlit_desk.py      then add /review to the address it prints
The list comes from the store (list_parked, the approval inbox's function), never from a
page's memory, so it outlives a reload and a restart. Each button resumes its own row's
thread id, and the reviewer's name rides in the run's context, which is where the refund
tool reads the actor it writes on the ledger row.

Break flag (set it, run the page, then unset it):
  DATAFLOW_UI_NO_REVIEWER=1  the resume carries no run context: the ledger row has no actor
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from dataflow.ambient.inbox import list_parked
from dataflow.ui.desk_core import decide, shared_desks


def act(desk, ref: str, action: str, reviewer: str, reason: str = "") -> None:
    out = decide(desk, ref, action, reviewer, reason)
    if out["acted"]:
        st.session_state.outcomes.append(f"{ref}: {out['reply']}")
    else:
        st.session_state.outcomes.append(f"{ref} was no longer waiting, so nothing was written.")
    st.rerun()


st.title("Refunds waiting for review")
store, _, desk = shared_desks()
reviewer = st.sidebar.text_input("Your name")
st.sidebar.caption("It goes on the ledger row. Typed here, it is a claim, not a login.")
st.session_state.setdefault("outcomes", [])
for line in st.session_state.outcomes:
    st.success(line)
rows = list_parked(store, desk)  # read again on every run, before any button acts
st.write(f"{len(rows)} waiting")
st.button("Refresh")
for row in rows:
    ref, card = row["thread_id"], row["payload"]
    with st.container(border=True):
        st.markdown(f"**{card['order_id']}**, a refund of {card['amount']} (`{ref}`)")
        st.write("Customer wrote: " + str(row["ticket"]))
        st.write("Policy the desk found: " + str(card["policy"]))
        st.write(str(card["question"]))
        reason = st.text_input("Reason (needed to reject)", key="why-" + ref)
        left, right = st.columns(2)
        if left.button("Approve", key="ok-" + ref, disabled=not reviewer):
            act(desk, ref, "approve", reviewer)
        if right.button("Reject", key="no-" + ref, disabled=not (reviewer and reason)):
            act(desk, ref, "reject", reviewer, reason)
if not reviewer:
    st.caption("Type your name in the sidebar to approve or reject.")
