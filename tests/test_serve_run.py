"""POST /run door. Pytest stays green with the fixture model."""

from __future__ import annotations

from pathlib import Path

import pytest

from dataflow.serve import app as serve


@pytest.fixture
def run_client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_UI_MODEL", "fixture")
    monkeypatch.setenv("DATAFLOW_CHECKPOINTER", "memory")
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(tmp_path / "refunds.jsonl"))
    monkeypatch.setenv("DATAFLOW_HTTP_LOG", str(tmp_path / "http.jsonl"))
    monkeypatch.delenv("DATAFLOW_API_KEYS", raising=False)
    monkeypatch.delenv("DATAFLOW_RATE_LIMIT", raising=False)
    monkeypatch.delenv("DATAFLOW_SKIP_API_KEY", raising=False)
    monkeypatch.delenv("DATAFLOW_BROKEN_HEALTH", raising=False)
    monkeypatch.delenv("DATAFLOW_DROP_REQUEST_ID", raising=False)
    monkeypatch.delenv("DATAFLOW_SKIP_INTERRUPT", raising=False)
    monkeypatch.delenv("DATAFLOW_RATE_LIMIT_OFF", raising=False)
    serve.reset_runtime()
    from fastapi.testclient import TestClient

    with TestClient(serve.app) as client:
        yield client


def test_health_ok(run_client):
    response = run_client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["service"] == "dataflow"


def test_run_free_text_422(run_client):
    response = run_client.post("/run", json="just a string")
    assert response.status_code == 422


def test_run_ticket_returns_thread_and_reply(run_client):
    response = run_client.post(
        "/run",
        json={"ticket": "What is the customer return window?"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["thread_id"]
    assert len(body["thread_id"]) <= 255
    assert body["reply"]
    assert body["parked"] is False


def test_parked_refund_resumes_sqlite(tmp_path, monkeypatch):
    db = tmp_path / "ck.sqlite"
    monkeypatch.setenv("DATAFLOW_UI_MODEL", "fixture")
    monkeypatch.setenv("DATAFLOW_CHECKPOINTER", "sqlite")
    monkeypatch.setenv("DATAFLOW_SQLITE_PATH", str(db))
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(tmp_path / "refunds.jsonl"))
    monkeypatch.setenv("DATAFLOW_HTTP_LOG", str(tmp_path / "http.jsonl"))
    monkeypatch.delenv("DATAFLOW_API_KEYS", raising=False)
    serve.reset_runtime()
    from fastapi.testclient import TestClient

    with TestClient(serve.app) as client:
        first = client.post(
            "/run",
            json={
                "ticket": "Please refund order DF-1001. The desk lamp is unused."
            },
        )
        assert first.status_code == 200
        body = first.json()
        assert body["parked"] is True
        tid = body["thread_id"]
        payload = body.get("payload") or {}
        assert payload.get("action") == "refund"
    serve.reset_runtime()
    with TestClient(serve.app) as client:
        again = client.post("/run", json={"thread_id": tid})
        assert again.status_code == 200
        parked = again.json()
        assert parked["parked"] is True
        assert parked["thread_id"] == tid
        assert (parked.get("payload") or {}).get("action") == "refund"
        assert Path(db).is_file()


REFUND_TICKET = "Please refund order DF-1001. The desk lamp is unused."


def _park_then_forget(tmp_path, monkeypatch):
    """Park a refund through the real door path (the suite's scripted model, a SQLite
    saver), then restart with the door's map gone: no meta file, an empty _thread_meta.
    That is what a restart on Postgres leaves, where the map is never written to disk."""
    import config
    from dataflow.ops import tracer as tracer_mod
    from tests.fixtures.fake_model import FakeChatModel

    db = tmp_path / "ck.sqlite"
    monkeypatch.delenv("DATAFLOW_UI_MODEL", raising=False)
    monkeypatch.delenv("DATAFLOW_API_KEYS", raising=False)
    monkeypatch.delenv("DATAFLOW_FORGET_THREADS", raising=False)
    monkeypatch.delenv("DATAFLOW_SKIP_INTERRUPT", raising=False)
    monkeypatch.setenv("DATAFLOW_CHECKPOINTER", "sqlite")
    monkeypatch.setenv("DATAFLOW_SQLITE_PATH", str(db))
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(tmp_path / "refunds.jsonl"))
    monkeypatch.setenv("DATAFLOW_HTTP_LOG", str(tmp_path / "http.jsonl"))
    monkeypatch.setattr(tracer_mod, "TRACES_DIR", tmp_path / "traces")
    monkeypatch.setattr(config, "get_chat_model", lambda *a, **k: FakeChatModel(route="refund"))
    serve.reset_runtime()
    from fastapi.testclient import TestClient

    with TestClient(serve.app) as client:
        first = client.post("/run", json={"ticket": REFUND_TICKET})
        assert first.status_code == 200
        body = first.json()
        assert body["parked"] is True
        assert (body.get("payload") or {}).get("amount") == 49.0
    meta = Path(str(db) + ".meta.json")
    assert meta.is_file()
    meta.unlink()
    serve.reset_runtime()
    assert serve._thread_meta == {}
    return body["thread_id"]


def test_approve_by_thread_id_after_restart_asks_the_saver(tmp_path, monkeypatch):
    from dataflow.tools import refund as refund_mod

    tid = _park_then_forget(tmp_path, monkeypatch)
    from fastapi.testclient import TestClient

    with TestClient(serve.app) as client:
        done = client.post("/run", json={"thread_id": tid, "resume": "approve"})
    assert done.status_code == 200
    out = done.json()
    assert out["thread_id"] == tid
    assert out["reply"] == "Refund issued for order DF-1001. Amount: 49.0."
    rows = refund_mod.read_refunds()
    assert len(rows) == 1
    assert rows[0]["order_id"] == "DF-1001" and rows[0]["amount"] == 49.0


def test_forget_threads_flag_keeps_the_old_miss(tmp_path, monkeypatch):
    from dataflow.tools import refund as refund_mod

    tid = _park_then_forget(tmp_path, monkeypatch)
    monkeypatch.setenv("DATAFLOW_FORGET_THREADS", "1")
    from fastapi.testclient import TestClient

    with TestClient(serve.app) as client:
        swallowed = client.post("/run", json={"thread_id": tid, "resume": "approve"})
    assert swallowed.status_code == 200
    assert swallowed.json()["reply"] == ""
    assert swallowed.json()["parked"] is False
    assert refund_mod.read_refunds() == []
