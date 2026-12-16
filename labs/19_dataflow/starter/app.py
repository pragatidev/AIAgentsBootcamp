"""A FastAPI door with a fixture desk behind it: health plus POST /run, for smoke.py beside it.

The fixture answers from the ticket's words, so the smoke tests the door (the routes, the status codes, the reply's
shape) and never the agent. The real desk's door is dataflow/serve/app.py; its smoke is deploy/smoke.py.
"""

from __future__ import annotations

from typing import Any

from dataflow.graphs.rag_graph import REFUSE_TEMPLATE

try:
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse
except ImportError:
    FastAPI = None  # type: ignore[misc, assignment]
    Request = None  # type: ignore[misc, assignment]
    JSONResponse = None  # type: ignore[misc, assignment]


def health() -> dict:
    return {"ok": True, "service": "dataflow"}


def fixture_reply(question: str) -> dict[str, Any]:
    q = (question or "").lower()
    if "refund" in q:
        return {
            "answer": "Refund parked for a reviewer.",
            "refuse": False,
            "parked": True,
            "route": "refund",
            "thread_id": "fixture-park",
            "payload": {
                "action": "refund",
                "order_id": "DF-1001",
                "amount": 49.0,
            },
        }
    unknown = ("coffee", "gym", "warranty", "lounge", "beans")
    if any(word in q for word in unknown):
        return {
            "answer": REFUSE_TEMPLATE.format(q=question),
            "refuse": True,
            "parked": False,
            "route": "refuse",
            "thread_id": "fixture-refuse",
        }
    if "df-100" in q or "order" in q:
        return {
            "answer": "Order DF-1002 is in_transit. Item: USB-C hub.",
            "refuse": False,
            "parked": False,
            "route": "lookup",
            "thread_id": "fixture-lookup",
        }
    return {
        "answer": "The customer return window is 30 days from delivery.",
        "refuse": False,
        "parked": False,
        "route": "retrieve",
        "thread_id": "fixture-policy",
    }


def desk_reply(question: str) -> dict[str, Any]:
    """The fixture desk, always: this door has no real desk behind it."""
    return fixture_reply(question)


def _build_app():
    if FastAPI is None:
        return None
    app = FastAPI()

    @app.get("/health")
    def health_route() -> dict:
        return health()

    @app.post("/run")
    async def run_route(request: Request) -> Any:
        try:
            payload = await request.json()
        except Exception:
            return JSONResponse({"detail": "ticket is required"}, status_code=422)
        if not isinstance(payload, dict):
            return JSONResponse({"detail": "ticket is required"}, status_code=422)
        ticket = str(payload.get("ticket") or "").strip()
        if not ticket:
            return JSONResponse({"detail": "ticket is required"}, status_code=422)
        result = desk_reply(ticket)
        return {
            "thread_id": str(result.get("thread_id") or "desk"),
            "route": str(result.get("route") or ""),
            "reply": str(result.get("answer") or ""),
            "parked": bool(result.get("parked")),
            "payload": result.get("payload"),
        }

    return app


app = _build_app()
