"""Check a ranking summary against its table. No model.

A recruiter acts on the sentence, not on the table, so the sentence has to hold to the table. check_summary fails a
summary that names a candidate who is not in the table, says a number that is not one of the table's scores, or leaves
out anyone at the top score.
"""

from __future__ import annotations

import re
from pathlib import Path

__all__ = ["check_summary", "pile_names"]

RESUMES_DIR = Path(__file__).resolve().parent / "data" / "resumes"
NUMBER = re.compile(r"(?<![\w.])\d+(?!\w|\.\d)")


def pile_names() -> list[str]:
    """Every candidate in the resume folder, from the file names (Resume - <name>.markdown)."""
    return sorted(p.stem.removeprefix("Resume - ") for p in RESUMES_DIR.glob("*.markdown"))


def check_summary(summary: str, rows: list[dict], known_names: list[str] | None = None) -> dict:
    """rows are the table: dicts with name and score. known_names are the names a summary could say (the pile)."""
    names_in_table = {str(r["name"]) for r in rows}
    scores = {int(r["score"]) for r in rows}
    known = set(known_names if known_names is not None else pile_names()) | names_in_table
    named = sorted(name for name in known if name in summary)
    not_in_table = [name for name in named if name not in names_in_table]
    numbers = sorted({int(n) for n in NUMBER.findall(summary)})
    not_a_score = [n for n in numbers if n not in scores]
    top = max(scores) if scores else None
    at_top = sorted(str(r["name"]) for r in rows if int(r["score"]) == top)
    top_missing = [name for name in at_top if name not in summary]
    why = []
    if not_in_table:
        why.append("names someone not in the table: " + ", ".join(not_in_table))
    if not_a_score:
        why.append("says a number the table does not hold: " + ", ".join(map(str, not_a_score)))
    if top_missing:
        why.append(f"leaves out a candidate at the top score {top}: " + ", ".join(top_missing))
    return {
        "ok": not why,
        "top_score": top,
        "at_top": at_top,
        "named": named,
        "named_not_in_table": not_in_table,
        "numbers_not_in_table": not_a_score,
        "top_missing": top_missing,
        "why": "; ".join(why) if why else "every name is in the table, every number is a score, the top is all there",
    }
