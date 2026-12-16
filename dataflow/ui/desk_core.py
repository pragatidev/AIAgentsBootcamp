"""What the DataFlow screen's pages call: the store, the two desks, and the run loops.

The pages only draw. Everything here is plain Python a test can call with no browser.

The store is a LangGraph checkpointer, chosen the way the service door
(dataflow/serve/app.py) chooses one:
  DATAFLOW_CHECKPOINTER  sqlite (the screen's default), postgres, or memory
  DATAFLOW_SQLITE_PATH   the SQLite file; the screen's default is dataflow/data/screen_checkpoints.sqlite
  DATAFLOW_PG_URL        the Postgres URL when DATAFLOW_CHECKPOINTER=postgres
Give the screen and the door the same settings and they share one store.
"""

from __future__ import annotations

import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

from langchain_core.messages import AIMessageChunk
from langgraph.types import Command

from config import get_chat_model
from dataflow.ambient.inbox import list_parked
from dataflow.graphs.rag_graph import build_rag_graph
from dataflow.graphs.v4_hitl import build_v4_hitl

ROOT = Path(__file__).resolve().parents[2]
SCREEN_SQLITE = ROOT / "dataflow" / "data" / "screen_checkpoints.sqlite"

# Only these nodes write words for the customer. Every other node's tokens
# (the route's JSON, the grader's JSON) are for the graph, never the bubble.
WRITER_NODES = frozenset({"generate", "answer"})

WAITING_LINE = "A person is reviewing this refund. Your reference is {ref}."


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _kind() -> str:
    return os.environ.get("DATAFLOW_CHECKPOINTER", "").strip().lower() or "sqlite"


def _sqlite_path() -> Path:
    raw = os.environ.get("DATAFLOW_SQLITE_PATH", "").strip()
    return Path(raw) if raw else SCREEN_SQLITE


def store_name() -> str:
    """One line a page can show: which store this screen reads and writes."""
    kind = _kind()
    if kind == "sqlite":
        path = _sqlite_path().resolve()
        return "sqlite " + (path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix())
    return kind


def make_checkpointer() -> Any:
    """The store both pages share. SQLite unless DATAFLOW_CHECKPOINTER says otherwise."""
    kind = _kind()
    if kind == "postgres":
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        url = os.environ.get("DATAFLOW_PG_URL", "").strip() or os.environ.get("POSTGRES_URL", "").strip()
        if not url:
            raise RuntimeError("DATAFLOW_PG_URL is empty")
        pool = ConnectionPool(
            conninfo=url,
            min_size=1,
            max_size=4,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        pool.open(wait=True, timeout=5)
        saver = PostgresSaver(pool)
        saver.setup()
        return saver
    if kind == "memory":
        from langgraph.checkpoint.memory import InMemorySaver

        return InMemorySaver()
    from langgraph.checkpoint.sqlite import SqliteSaver

    path = _sqlite_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    saver = SqliteSaver(sqlite3.connect(str(path), check_same_thread=False))
    saver.setup()
    return saver


def refund_desk(checkpointer: Any, model: Any = None) -> Any:
    """The refund desk on this checkpointer: it parks every refund for a person."""
    return build_v4_hitl(checkpointer=checkpointer, model=model or get_chat_model())


def open_desks(checkpointer: Any = None, model: Any = None) -> tuple[Any, Any, Any]:
    """The store, the agentic RAG desk for questions, and the refund desk on the store."""
    model = model or get_chat_model()
    saver = checkpointer if checkpointer is not None else make_checkpointer()
    rag = build_rag_graph(model=model, scope="all")
    return saver, rag, refund_desk(saver, model=model)


def looks_like_refund(text: str) -> bool:
    """The same split the service door makes: refund tickets go to the refund desk."""
    return "refund" in (text or "").lower()


def new_ticket_id() -> str:
    return "ticket-" + uuid.uuid4().hex[:8]


def thread_config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": str(thread_id)}}


def stream_answer(rag: Any, question: str) -> Iterator[tuple]:
    """Run one question on the agentic RAG desk and yield what a page draws.

    ("step", node, seconds) as each node finishes (the updates lane),
    ("token", text) as a writer node writes (the messages lane),
    then ("final", answer, sources) once, from the finished state.
    """
    all_tokens = _flag("DATAFLOW_UI_ALL_TOKENS")  # BREAK: every node's tokens reach the bubble
    t0 = time.perf_counter()
    final: dict[str, Any] = {}
    for part in rag.stream({"question": question}, stream_mode=["updates", "messages"], version="v2"):
        if part["type"] == "updates":
            for node, update in part["data"].items():
                yield ("step", node, round(time.perf_counter() - t0, 1))
                if isinstance(update, dict):
                    final.update(update)
        elif part["type"] == "messages":
            chunk, meta = part["data"]
            text = chunk.content if isinstance(chunk, AIMessageChunk) and isinstance(chunk.content, str) else ""
            if text and (all_tokens or meta.get("langgraph_node") in WRITER_NODES):
                yield ("token", text)
    answer = str(final.get("answer") or final.get("reply") or "")
    rows = [row for row in final.get("sources") or [] if isinstance(row, dict) and row.get("source")]
    yield ("final", answer, list(dict.fromkeys(str(row["source"]) for row in rows)))


def stream_refund(desk: Any, ticket: str, thread_id: str) -> Iterator[tuple]:
    """Run one refund ticket on its own thread and yield ("step", node, seconds) as each node finishes."""
    t0 = time.perf_counter()
    for part in desk.stream({"ticket": ticket}, thread_config(thread_id), stream_mode="updates", version="v2"):
        for node in part["data"]:
            if not str(node).startswith("__"):
                yield ("step", node, round(time.perf_counter() - t0, 1))


def ticket_status(desk: Any, thread_id: str) -> dict[str, Any]:
    """Where a ticket stands, read from the checkpointer, never from the page.

    {"state": "waiting", "payload": ...} while it is parked for a person,
    {"state": "done", "reply": ...} once it has finished,
    {"state": "unknown"} when this store has no such thread.
    """
    snap = desk.get_state(thread_config(thread_id))
    if snap.interrupts:
        return {"state": "waiting", "payload": snap.interrupts[0].value}
    if not snap.values:
        return {"state": "unknown"}
    return {"state": "done", "reply": str(snap.values.get("reply") or "")}


# The September reviewer helpers. The reviewer's page replaces them.


def _resume(graph: Any, thread_id: str, decision: Any) -> dict[str, Any]:
    cfg = thread_config(thread_id)
    result = graph.invoke(Command(resume=decision), cfg)
    values = result if isinstance(result, dict) else {}
    snap = graph.get_state(cfg)
    merged = dict(snap.values or {})
    for key, val in values.items():
        if not str(key).startswith("__"):
            merged[key] = val
    return {
        "thread_id": thread_id,
        "reply": merged.get("reply"),
        "refund": merged.get("refund"),
        "decision": merged.get("decision"),
        "actor": merged.get("actor"),
        "order": merged.get("order"),
    }


def approve(graph: Any, thread_id: str, actor: str = "reviewer") -> dict[str, Any]:
    """Resume a parked thread with yes. Returns the refund row."""
    return _resume(
        graph,
        thread_id,
        {"action": "approve", "actor": actor},
    )


def reject(
    graph: Any,
    thread_id: str,
    reason: str,
    actor: str = "reviewer",
) -> dict[str, Any]:
    """Resume with no plus a reason. Typed miss, no refund row."""
    return _resume(
        graph,
        thread_id,
        {"action": "reject", "reason": reason, "actor": actor},
    )


def edit(
    graph: Any,
    thread_id: str,
    payload: dict[str, Any],
    actor: str = "reviewer",
) -> dict[str, Any]:
    """Resume with the changed payload (amount or reason)."""
    decision: dict[str, Any] = {"action": "approve", "actor": actor}
    if payload:
        if "amount" in payload and payload["amount"] is not None:
            decision["amount"] = payload["amount"]
        if "reason" in payload and payload["reason"] is not None:
            decision["reason"] = payload["reason"]
    return _resume(graph, thread_id, decision)


def _age_seconds(parked_at: Any) -> float:
    import time
    from datetime import datetime

    now = time.time()
    if parked_at is None or parked_at == "":
        return 0.0
    if isinstance(parked_at, (int, float)):
        return max(0.0, now - float(parked_at))
    text = str(parked_at).strip()
    if not text:
        return 0.0
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return max(0.0, now - dt.timestamp())
    except ValueError:
        return 0.0


def inbox_rows(checkpointer: Any, graph: Any) -> list[dict[str, Any]]:
    """One row per parked thread: id, age in seconds, payload."""
    rows = list_parked(checkpointer, graph)
    out: list[dict[str, Any]] = []
    for row in rows:
        out.append(
            {
                "thread_id": row.get("thread_id"),
                "age_seconds": round(_age_seconds(row.get("parked_at")), 1),
                "payload": row.get("payload"),
                "ticket": row.get("ticket"),
                "parked_at": row.get("parked_at"),
            }
        )
    return out
