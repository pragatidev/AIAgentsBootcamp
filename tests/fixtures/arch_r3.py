"""Scripted models, scripts and fixture texts for the Section 26 and 27 lab tests (ARCH-R3).

Every scripted model here is R2's RoleChat, which is R1's ScriptedChat with replies chosen by the messages: every
call is 100 tokens in and 10 out, so a test knows a run's bill before the run, and a callback on the run sees
every call, the reader subagent's included.

- research_script (Labs 26.2, 26.3): the research agent writes a two-item plan, hands one file to the reader
  through task, marks the plan done, writes the report, and stops. The reader reads the file, then answers.
- shipping_script (Lab 26.4): the agent reads wiki/shipping.md itself, writes a report whose Sources section
  names that file, and stops.
- desk_routes (Labs 27.2, 27.4, 27.5): the v4 desk's classifier, answered from the ticket's words: refund when
  the ticket asks for one, lookup otherwise.

UNREAD_REPORT is the labelled fixture Lab 26.4's second cell reads: a report written by hand for that cell. It
cites wiki/shipping.md, which UNREAD_REPORT_READS says the agent read, and the customer-facing terms of service,
which no agent opened. Both files exist in the knowledge base.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain_core.messages import BaseMessage

from tests.fixtures.arch_r1 import USAGE, ScriptedChat
from tests.fixtures.arch_r2 import RoleChat, system_of, tool_calls, tools_seen

__all__ = [
    "PLAN",
    "PLAN_DONE",
    "READER_ANSWER",
    "REPORT",
    "REPORT_PATH",
    "SHIPPING_REPORT",
    "TASK_DESCRIPTION",
    "UNREAD_REPORT",
    "UNREAD_REPORT_READS",
    "USAGE",
    "RoleChat",
    "ScriptedChat",
    "busy_day",
    "desk_model",
    "desk_routes",
    "research_model",
    "research_script",
    "shipping_model",
    "shipping_script",
]

PLAN = [
    {"content": "List the documents", "status": "in_progress"},
    {"content": "Write the report", "status": "pending"},
]
PLAN_DONE = [
    {"content": "List the documents", "status": "completed"},
    {"content": "Write the report", "status": "completed"},
]
TASK_DESCRIPTION = "Read wiki/return_policy.md and return the return-complaint themes with quotes."
READER_ANSWER = "wiki/return_policy.md: returns are allowed within 30 days of delivery for unused items."
REPORT_PATH = "/reports/return_complaints.md"
REPORT = (
    "# Return complaints\n\n"
    "1. Customers return unused items inside the 30 day window.\n\n"
    "Sources: wiki/return_policy.md\n"
)
SHIPPING_REPORT = (
    "# Shipping delays\n\n"
    "1. Standard shipping takes 5 business days; customers wait longer.\n\n"
    "## Sources\n"
    "- wiki/shipping.md\n"
)


def _ask(tool: str, **args: Any):
    """One tool request whose arguments may include a key called name (read_document's)."""
    return tool_calls((tool, args))


def research_script(messages: Any) -> Any:
    """Labs 26.2 and 26.3: plan, hand one file to the reader, mark the plan done, write the report, stop."""
    seen = tools_seen(messages)
    if "You read one DataFlow document" in system_of(messages):
        return READER_ANSWER if "read_document" in seen else _ask("read_document", name="wiki/return_policy.md")
    if not seen:
        return _ask("write_todos", todos=PLAN)
    if seen == ["write_todos"]:
        return _ask("task", description=TASK_DESCRIPTION, subagent_type="reader")
    if "write_file" not in seen and seen.count("write_todos") < 2 and "task" in seen:
        return _ask("write_todos", todos=PLAN_DONE)
    if "write_file" not in seen:
        return _ask("write_file", file_path=REPORT_PATH, content=REPORT)
    return "Wrote " + REPORT_PATH + ". Nothing was missing."


def research_model() -> RoleChat:
    return RoleChat(by_role=research_script)


def shipping_script(messages: Any) -> Any:
    """Lab 26.4: read wiki/shipping.md, write the report that cites it, stop."""
    seen = tools_seen(messages)
    if "read_document" not in seen:
        return _ask("read_document", name="wiki/shipping.md")
    if "write_file" not in seen:
        return _ask("write_file", file_path="/reports/shipping_delays.md", content=SHIPPING_REPORT)
    return "Wrote /reports/shipping_delays.md."


def shipping_model() -> RoleChat:
    return RoleChat(by_role=shipping_script)


# Lab 26.4, second cell: a report written by hand for the cell, and the files the agent read.
UNREAD_REPORT = (
    "# Shipping delays (a fixture report, written by hand for this cell)\n\n"
    "1. Standard shipping takes 5 business days inside the country.\n"
    "2. Late parcels may be refunded under the terms of service.\n\n"
    "## Sources\n"
    "- wiki/shipping.md\n"
    "- knowledge_base/customer_facing/terms_of_service.markdown\n"
)
UNREAD_REPORT_READS = ["wiki/shipping.md"]


def desk_routes(messages: Any) -> dict[str, str]:
    """The v4 desk's classifier: refund when the ticket asks for one, lookup otherwise."""
    text = "\n".join(str(m.content) for m in messages if isinstance(m, BaseMessage) and m.type == "human")
    if not text:
        text = "\n".join(str(m.get("content", "")) for m in messages if isinstance(m, dict) and m.get("role") == "user")
    return {"route": "refund" if "refund" in text.lower() else "lookup"}


def desk_model() -> RoleChat:
    return RoleChat(structured={"HitlDecision": desk_routes})


def busy_day(path: Path, date: str = "2026-08-20", n: int = 25) -> list[dict]:
    """Write n tickets on one date to path, every fifth a refund request, and return them (Lab 27.5's test)."""
    rows = []
    for i in range(n):
        order = f"DF-{1001 + (i % 10):04d}"
        text = f"Order {order}: I want a refund." if i % 5 == 0 else f"Where is order {order}?"
        rows.append({"ticket_id": f"T-9{i:03d}", "customer_id": f"C-9{i:03d}", "text": text,
                     "created_at": f"{date}T{8 + i // 6:02d}:{(i * 7) % 60:02d}:00Z"})
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return rows
