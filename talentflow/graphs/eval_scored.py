"""TalentFlow evaluator and optimizer, scored in code. The same writer as eval_optimize.py, its rubric's four
criteria and one more, but the model is asked only for the three scores that need judgment.

Under 180 words is a count, and a bracket placeholder left in the draft is a search, so code checks both. The
weighted total is arithmetic, so code adds it, with the weights from talentflow/evals/email_rubric_scored.json.
stop_reason is the stop rule: the bar reached, or the cap hit, or an empty string to send the draft back.
"""

from __future__ import annotations

import json
import re
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from dataflow.envelope import DeskContext
from talentflow.graphs.critic import _resolve_chat, writer
from talentflow.graphs.eval_optimize import RUBRIC_PATH, EvalState, _first_line, load_rubric

__all__ = [
    "JUDGE_SYSTEM",
    "JudgedScores",
    "PLACEHOLDER",
    "SCORED_RUBRIC_PATH",
    "WORD_LIMIT",
    "build_eval_scored",
    "evaluate",
    "score_draft",
    "stop_reason",
]

WORD_LIMIT = 180
PLACEHOLDER = re.compile(r"\[[^\[\]\n]*\]")
SCORED_RUBRIC_PATH = RUBRIC_PATH.with_name("email_rubric_scored.json")

JUDGE_SYSTEM = (
    "You score a TalentFlow outreach mail. "
    "Give each of the three criteria a number from 0 to 1. "
    "Score only what the draft actually says."
)


class JudgedScores(BaseModel):
    names_the_candidate: float = Field(description="0 to 1, the mail names the candidate from the resume")
    names_the_role: float = Field(description="0 to 1, the mail names the role title from the job file")
    cites_one_resume_skill: float = Field(description="0 to 1, the mail cites one skill on the resume")


def score_draft(draft: str, judged: dict, rubric: dict) -> dict:
    """The model's three scores, the word count and the placeholder check in code, and the weighted total in code."""
    words = len(draft.split())
    scores = {**judged, "under_180_words": 1.0 if words < WORD_LIMIT else 0.0}
    scores["no_bracket_placeholder"] = 0.0 if PLACEHOLDER.search(draft) else 1.0
    weights = {criterion["id"]: criterion["weight"] for criterion in rubric["criteria"]}
    total = round(sum(weights[key] * float(scores[key]) for key in weights), 4)
    return {**scores, "words": words, "total": total}


def stop_reason(total: float, attempts: int, rubric: dict) -> str:
    """Stop at the bar or at the cap; an empty reason sends the draft back to the writer."""
    if total >= rubric["bar"]:
        return "bar reached"
    if attempts >= rubric["cap"]:
        return "cap hit"
    return ""


def _judged_payload(decision: Any) -> dict[str, float]:
    keys = ("names_the_candidate", "names_the_role", "cites_one_resume_skill")
    if hasattr(decision, "model_dump"):
        decision = decision.model_dump()
    return {key: float(decision.get(key) or 0) for key in keys}


def evaluate(state, runtime=None, *, model=None, rubric=None, score=score_draft, stop=stop_reason):
    """Ask the model for the three judged scores, score in code, apply the stop rule, keep a history row."""
    chat = _resolve_chat(runtime, model)
    spec = rubric if rubric is not None else load_rubric(SCORED_RUBRIC_PATH)
    draft = str(state.get("draft") or "")
    judges = [c for c in spec["criteria"] if c["id"] in JudgedScores.model_fields]
    decision = chat.with_structured_output(JudgedScores).invoke(
        [
            {"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": "Criteria:\n" + json.dumps(judges, indent=2) + "\n\nDraft:\n" + draft},
        ]
    )
    scores = score(draft, _judged_payload(decision), spec)
    attempts = int(state.get("attempts") or 0) + 1
    history = [*(state.get("history") or []), {"attempt": attempts, "scores": scores, "draft": draft, "first_line": _first_line(draft)}]
    update: dict[str, Any] = {"scores": scores, "attempts": attempts, "history": history, "revision": draft}
    reason = stop(scores["total"], attempts, spec)
    if reason:
        update["stop_reason"] = reason
    return update


def _after_evaluate(state: EvalState) -> str:
    return END if state.get("stop_reason") else "writer"


def build_eval_scored(model=None, *, rubric=None, score=score_draft, stop=stop_reason):
    spec = rubric if rubric is not None else load_rubric(SCORED_RUBRIC_PATH)

    def writer_node(state: EvalState, runtime: Runtime[DeskContext] | None = None) -> dict[str, Any]:
        return writer(state, runtime=runtime, model=model)

    def evaluator_node(state: EvalState, runtime: Runtime[DeskContext] | None = None) -> dict[str, Any]:
        return evaluate(state, runtime=runtime, model=model, rubric=spec, score=score, stop=stop)

    builder = StateGraph(EvalState, context_schema=DeskContext)
    builder.add_node("writer", writer_node)
    builder.add_node("evaluator", evaluator_node)
    builder.add_edge(START, "writer")
    builder.add_edge("writer", "evaluator")
    builder.add_conditional_edges("evaluator", _after_evaluate, ["writer", END])
    return builder.compile()
