"""Where is my refund? A read tool on the refunds ledger: the DataFlow capstone's reference change (lecture 36.2).

It reads dataflow/data/refunds.jsonl (or DATAFLOW_REFUNDS_PATH) for one order and says whether a refund is on file,
how much, and who approved it. It never writes and never parks: a read needs no reviewer. The door answers a ticket
that asks for a refund's status with it, before any graph runs (dataflow/serve/app.py, _refund_status_run).
"""

from __future__ import annotations

import re

from langchain.tools import tool

from dataflow.tools.refund import read_refunds

__all__ = ["ORDER", "asks_refund_status", "refund_status", "status_sentence"]

ORDER = re.compile(r"\bDF-\d{4}\b", re.IGNORECASE)
ASKS = re.compile(
    r"\bwhere(?:'s| is) my refund\b|\brefund status\b|\bstatus of my refund\b|\b(?:has|did) my refund\b",
    re.IGNORECASE,
)


def asks_refund_status(ticket: str) -> bool:
    """A question about a refund already asked for, naming its order. Asking for a new refund is not this."""
    return bool(ASKS.search(ticket or "")) and bool(ORDER.search(ticket or ""))


def status_sentence(order_id: str, rows: list[dict] | None = None) -> str:
    order_id = order_id.upper()
    rows = read_refunds() if rows is None else rows
    mine = [r for r in rows if str(r.get("order_id") or "").upper() == order_id and r.get("refunded")]
    if not mine:
        return (f"No refund is on file for order {order_id}. If you asked for one, it may still be waiting for a "
                "reviewer.")
    last = mine[-1]
    who = last.get("actor") or "a reviewer"
    return f"A refund of {last.get('amount')} for order {order_id} is on file, approved by {who}."


@tool
def refund_status(order_id: str) -> str:
    """Read the refunds ledger for one order (DF-1001): is a refund on file, how much, approved by whom. Never writes."""
    return status_sentence(order_id)
