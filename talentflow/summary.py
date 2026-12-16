"""The ranking summary: the facts a recruiter acts on come from code, the model writes the words around them.

top_line is written by code from the table: the top score and everyone at it. The model then writes three sentences
after it, from the table, told not to repeat the top line. check.py checks the whole summary either way.

BREAK: set TALENTFLOW_MODEL_SUMMARY=1 and the summary is the model's own, as score_resumes.summarize writes it, with
no top line from code. On the full pile the model can then leave a candidate at the top score out (it did on
2026-12-16: three at 95, two named).
"""

from __future__ import annotations

import os
from typing import Any

from talentflow.graphs.score_resumes import ParentState, _content_text, _resolve_chat, summarize

__all__ = ["model_summary_kept", "sorted_rows", "table_text", "top_line", "write_summary", "summarize_by_code"]

WORDS_SYSTEM = (
    "You write three short sentences for a recruiter about a ranked table of candidates. "
    "The first line of the summary is already written and names everyone at the top score; do not repeat it, "
    "change it or argue with it. Use only names and scores that are in the table. Do not say any other number."
)


def model_summary_kept() -> bool:
    return os.environ.get("TALENTFLOW_MODEL_SUMMARY", "").strip().lower() in {"1", "true", "yes", "on"}


def sorted_rows(rows: list[dict]) -> list[dict]:
    """The order score_resumes.summarize uses: highest score first, then by name."""
    return sorted(rows, key=lambda r: (-int(r.get("score") or 0), str(r.get("name") or "")))


def table_text(rows: list[dict]) -> str:
    lines = ["name\tscore\tfit"]
    for row in sorted_rows(rows):
        lines.append(f"{row.get('name')}\t{row.get('score')}\t{row.get('fit')}")
    return "\n".join(lines)


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def top_line(rows: list[dict]) -> str:
    """Everyone at the top score, by name, written by code."""
    if not rows:
        return "No resume was scored."
    top = max(int(r["score"]) for r in rows)
    names = sorted(str(r["name"]) for r in rows if int(r["score"]) == top)
    return f"Top score {top}: {_join(names)}."


def write_summary(rows: list[dict], chat: Any) -> str:
    """The top line from code, then the model's sentences."""
    line = top_line(rows)
    message = chat.invoke(
        [
            {"role": "system", "content": WORDS_SYSTEM},
            {"role": "user", "content": table_text(rows) + "\n\nFirst line, already written:\n" + line},
        ]
    )
    return line + " " + _content_text(message).strip()


def summarize_by_code(state: ParentState, runtime: Any = None, *, model: Any = None) -> dict[str, str]:
    """The reduce step's last node: the table, then the summary (from code and the model, or the model alone)."""
    if model_summary_kept():
        return summarize(state, runtime=runtime, model=model)
    rows = list(state.get("scores") or [])
    chat = _resolve_chat(runtime, model)
    return {"ranking": table_text(rows) + "\n\n" + write_summary(rows, chat)}
