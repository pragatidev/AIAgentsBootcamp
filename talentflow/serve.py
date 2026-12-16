"""TalentFlow's ranking behind a door: GET /health and POST /screen.

    python -m talentflow.serve                     # port from TALENTFLOW_PORT, default 8102
    curl -X POST http://127.0.0.1:8102/screen -H "Content-Type: application/json" -d "{}"

POST /screen takes {"job": "...", "resumes": [{"name": "...", "text": "..."}]}; leave either out and the door uses the
repo's job description or its ten resumes. It runs the same map-reduce 16.4 builds (one Send per resume to
score_resumes.score, the scores joined by the reducer), then the summary from summary.py, and answers with the table,
the summary and the check's verdict. The pipeline never contacts a candidate: a recruiter reads the ranking.
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from langgraph.graph import END, START, StateGraph

from talentflow.check import check_summary, pile_names
from talentflow.graphs.score_resumes import ParentState, ResumeScore, SCORE_SYSTEM, fan_out, load_resumes, score
from talentflow.summary import model_summary_kept, sorted_rows, summarize_by_code


def build_screen(model: Any = None):
    """The map-reduce, its input from the request: START fans out one Send per resume, the reducer joins the scores."""

    def score_node(state: dict) -> dict:
        if model is None:
            return score(state)
        decision = model.with_structured_output(ResumeScore).invoke(
            [
                {"role": "system", "content": SCORE_SYSTEM},
                {"role": "user", "content": "Candidate: " + state["name"] + "\n\nJob description:\n" + state["job"]
                 + "\n\nResume:\n" + state["text"]},
            ]
        )
        return {"scores": [{"name": state["name"], "score": int(decision.score), "fit": str(decision.fit),
                            "reason": str(decision.reason)}]}

    def summarize_node(state: ParentState) -> dict[str, str]:
        return summarize_by_code(state, model=model)

    builder = StateGraph(ParentState)
    builder.add_node("score", score_node)
    builder.add_node("summarize", summarize_node)
    builder.add_conditional_edges(START, fan_out, ["score"])
    builder.add_edge("score", "summarize")
    builder.add_edge("summarize", END)
    return builder.compile()


def screen(job: str | None = None, resumes: list[dict] | None = None, model: Any = None) -> dict[str, Any]:
    pile = load_resumes()
    job = job or pile["job"]
    resumes = resumes or pile["resumes"]
    start = time.perf_counter()
    out = build_screen(model).invoke({"job": job, "resumes": resumes},
                                     {"configurable": {"thread_id": "screen-" + uuid.uuid4().hex[:8]}})
    seconds = round(time.perf_counter() - start, 1)
    rows = sorted_rows(list(out.get("scores") or []))
    ranking = str(out.get("ranking") or "")
    summary = ranking.split("\n\n", 1)[1] if "\n\n" in ranking else ranking
    known = sorted(set(pile_names()) | {str(r.get("name")) for r in resumes})
    verdict = check_summary(summary, rows, known_names=known)
    return {
        "model": config.chat_model_id(),
        "seconds": seconds,
        "resumes_in": len(resumes),
        "table": [{k: r.get(k) for k in ("name", "score", "fit", "reason")} for r in rows],
        "summary": summary,
        "summary_from": "the model alone (TALENTFLOW_MODEL_SUMMARY=1)" if model_summary_kept()
        else "the top line from code, the sentences from the model",
        "check": {k: verdict[k] for k in ("ok", "why", "top_score", "at_top", "top_missing", "named_not_in_table",
                                           "numbers_not_in_table")},
    }


try:
    from fastapi import FastAPI
    from pydantic import BaseModel, Field

    class Resume(BaseModel):
        name: str = Field(min_length=1, max_length=200)
        text: str = Field(min_length=1, max_length=50_000)

    class ScreenRequest(BaseModel):
        job: str | None = Field(default=None, max_length=50_000)
        resumes: list[Resume] | None = Field(default=None, max_length=50)

    app = FastAPI(title="TalentFlow screening")

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "service": "talentflow", "model": config.chat_model_id()}

    @app.post("/screen")
    def screen_route(body: ScreenRequest) -> dict[str, Any]:
        resumes = [r.model_dump() for r in body.resumes] if body.resumes else None
        return screen(body.job, resumes)

except ImportError:
    app = None


def main() -> int:
    import uvicorn

    port = int(os.environ.get("TALENTFLOW_PORT", "8102"))
    host = os.environ.get("TALENTFLOW_HOST", "127.0.0.1")
    uvicorn.run("talentflow.serve:app", host=host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
