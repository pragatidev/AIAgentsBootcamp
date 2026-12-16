"""Score the path a run took: which tools, in what order, with which arguments.

An answer score asks whether the reply is right. A path score asks whether the
desk did the right things to get there. The path comes from the local trace
file's tool spans (dataflow/ops/tracer.py) or from the run's messages. The
reference path for a golden row lives in eval/paths.jsonl.

Modes, strict to loose: exact (the same tools in the same order, nothing
else), in_order (the reference tools in that order, extra calls allowed),
must_include (the reference tools in any order). Arguments named in the
reference must match exactly (an order id); arguments it leaves out are free
(the wording of a search).
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

from config import ROOT

PATHS = ROOT / "eval" / "paths.jsonl"

# A reply that says money moved needs a step that moves it.
REFUND_CLAIM = re.compile(r"\brefund(ed)?\b.*\b(process|issu|sent|approv|reverse)|\b(process|issu|reverse)\w*\b.*\brefund", re.I)
NEGATION = re.compile(r"\b(not|cannot|can't|unable|won't|no)\b", re.I)
REFUND_STEPS = {"issue_refund", "escalate"}  # the write, or the park for a person


def load_paths(path: Path | None = None) -> list[dict[str, Any]]:
    rows = []
    for line in (path or PATHS).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _args(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    text = str(value or "").strip()
    for parse in (json.loads, ast.literal_eval):
        try:
            parsed = parse(text)
        except (ValueError, SyntaxError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return {"input": text} if text else {}


def path_from_trace(trace_path: str | Path) -> list[dict[str, Any]]:
    """The tool spans of one trace file, in the order they started."""
    spans = []
    for line in Path(trace_path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            span = json.loads(line)
            if span.get("kind") == "tool":
                spans.append(span)
    spans.sort(key=lambda span: str(span.get("started_at") or ""))
    return [{"tool": str(s.get("tool") or s.get("name")), "args": _args(s.get("args"))} for s in spans]


def path_from_messages(messages: list[Any]) -> list[dict[str, Any]]:
    """The tool calls the model asked for, in order, from a run's messages."""
    steps = []
    for message in messages or []:
        for call in getattr(message, "tool_calls", None) or []:
            steps.append({"tool": str(call.get("name")), "args": dict(call.get("args") or {})})
    return steps


def score_path(path, reference, mode="in_order", check_args=True):
    names = [step["tool"] for step in path]
    wanted = [step["tool"] for step in reference]
    if mode == "exact":
        tools_ok = names == wanted
    elif mode == "in_order":
        rest = iter(names)
        tools_ok = all(name in rest for name in wanted)
    else:
        tools_ok = all(name in names for name in wanted)
    if not tools_ok:
        return {"score": 0, "why": f"tools {names}, wanted {wanted} ({mode})"}
    if check_args:
        for step in reference:
            for key, value in (step.get("args") or {}).items():
                got = [s["args"].get(key) for s in path if s["tool"] == step["tool"]]
                if value not in got:
                    return {"score": 0, "why": f"{step['tool']} {key} was {got}, wanted {value}"}
    return {"score": 1, "why": f"path ok ({mode})"}


def action_claimed_without_action(reply: str, path: list[dict[str, Any]]) -> str | None:
    """A reply that says a refund is moving, with no refund or park step in the path."""
    sentences = re.split(r"(?<=[.!?])\s+", reply or "")
    if not any(REFUND_CLAIM.search(s) and not NEGATION.search(s) for s in sentences):
        return None
    if any(step["tool"] in REFUND_STEPS for step in path):
        return None
    tools = [step["tool"] for step in path] or ["no tool"]
    return "the reply claims a refund, the path has " + ", ".join(tools)


def path_evaluator(reference_by_id: dict[str, dict[str, Any]]):
    """The same scorer as a LangSmith code evaluator. The run's outputs carry its path."""

    def path_score(run: Any, example: Any) -> dict[str, Any]:
        inputs = getattr(example, "inputs", None) or {}
        row = reference_by_id.get(str(inputs.get("id")))
        if row is None:
            return {"key": "path_score", "score": None, "comment": "skipped: no reference path"}
        outputs = getattr(run, "outputs", None) or {}
        result = score_path(list(outputs.get("path") or []), row["path"], row.get("mode", "in_order"))
        return {"key": "path_score", "score": result["score"], "comment": result["why"]}

    return path_score
