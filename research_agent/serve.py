"""The research agent behind a door: GET /health and POST /report.

    python -m research_agent.serve                 # port from RESEARCH_PORT, default 8101
    curl -X POST http://127.0.0.1:8101/report -H "Content-Type: application/json" -d "{\"question\": \"...\"}"

POST /report takes {"question": "..."} and runs the agent once, on the model config.py names, in a folder of its own
under research_agent/reports/served/. It answers with the report, the files the run read, the files the report
cites, and the sensor's verdict. The Sources section is rebuilt by code from the read log (sources.py), so the
sensor is the alarm, not the fix.

Two caps keep a request a request: the recursion cap the command uses (RECURSION_LIMIT), and a time cap
(RESEARCH_TIME_CAP seconds, default 300). Past the time cap the door answers 504 and says so; the run it started is
not stopped and its report is not returned. A job much longer than a minute or two belongs in a background job.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from research_agent.__main__ import RECURSION_LIMIT
from research_agent.agent import PACKAGE_DIR, build_research_agent, find_report_files, make_real_backend, report_from_state
from research_agent.check import ReadLog, check_sources
from research_agent.sources import files_read, model_sources_kept, rebuild_sources

SERVED_DIR = PACKAGE_DIR / "reports" / "served"


def time_cap() -> float:
    return float(os.environ.get("RESEARCH_TIME_CAP", "300"))


def real_agent(root: Path) -> Any:
    """The agent the command builds, with its folder backend rooted at this request's own folder."""
    return build_research_agent(backend=make_real_backend(root))


AGENT_FACTORY: Callable[[Path], Any] = real_agent


class TimeCapHit(Exception):
    pass


def shown(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def run_report(question: str) -> dict[str, Any]:
    """One run: the agent, the read log, the report on disk, Sources from code, the sensor's verdict."""
    run_id = "r-" + uuid.uuid4().hex[:10]
    root = SERVED_DIR / run_id
    reads = ReadLog()
    agent = AGENT_FACTORY(root)
    box: dict[str, Any] = {}

    def work() -> None:
        try:
            box["result"] = agent.invoke(
                {"messages": [{"role": "user", "content": question}]},
                {"recursion_limit": RECURSION_LIMIT, "callbacks": [reads]},
            )
        except Exception as exc:  # the recursion cap lands here as GraphRecursionError
            box["error"] = type(exc).__name__ + ": " + str(exc).splitlines()[0][:200]

    start = time.perf_counter()
    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(time_cap())
    if worker.is_alive():
        raise TimeCapHit(f"the run passed the {time_cap():.0f} s time cap")
    seconds = round(time.perf_counter() - start, 1)
    on_disk = find_report_files(root)
    path, text = None, ""
    if on_disk:
        newest = max(on_disk, key=lambda p: p.stat().st_mtime)
        path, text = newest, newest.read_text(encoding="utf-8", errors="replace")
    elif isinstance(box.get("result"), dict):
        virtual, virtual_text = report_from_state(box["result"])
        if virtual:
            path = root / str(virtual).lstrip("/")
            text = virtual_text or ""
            path.parent.mkdir(parents=True, exist_ok=True)
    report = rebuild_sources(text, reads.paths) if text else ""
    if path is not None and report:
        path.write_text(report, encoding="utf-8")
    verdict = check_sources(report, reads.paths) if report else {
        "ok": False, "cited": [], "unread": [], "why": "the agent wrote no report"}
    return {
        "question": question,
        "model": config.chat_model_id(),
        "seconds": seconds,
        "run_error": box.get("error"),
        "report_path": shown(path) if path is not None else None,
        "written": bool(path is not None and path.is_file()),
        "report": report,
        "files_read": files_read(reads.paths),
        "reads_asked": list(reads.paths),
        "files_cited": verdict["cited"],
        "sources_from": "the model (RESEARCH_MODEL_SOURCES=1)" if model_sources_kept() else "the read log",
        "sensor": {"ok": verdict["ok"], "why": verdict["why"]},
    }


try:
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from pydantic import BaseModel, Field

    class ReportRequest(BaseModel):
        question: str = Field(min_length=3, max_length=2000)

    app = FastAPI(title="DataFlow research agent")

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "service": "research", "model": config.chat_model_id()}

    @app.post("/report")
    def report(body: ReportRequest) -> Any:
        try:
            return run_report(body.question)
        except TimeCapHit as exc:
            return JSONResponse(
                {"error": "time_cap", "detail": str(exc) + ". A job this long belongs in a background job."},
                status_code=504,
            )

except ImportError:
    app = None


def main() -> int:
    import uvicorn

    port = int(os.environ.get("RESEARCH_PORT", "8101"))
    host = os.environ.get("RESEARCH_HOST", "127.0.0.1")
    uvicorn.run("research_agent.serve:app", host=host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
