"""The page server the screen's labs share: it serves both pages and always stops. No browser, no model."""

from __future__ import annotations

import urllib.request

import pytest

from dataflow.ui.page_server import PageServer


def test_the_server_serves_and_stops_even_when_the_block_raises(tmp_path):
    env = {"DATAFLOW_SQLITE_PATH": str(tmp_path / "screen.sqlite"), "DATAFLOW_REFUNDS_PATH": str(tmp_path / "refunds.jsonl")}
    with pytest.raises(RuntimeError, match="a wait timed out"):
        with PageServer(env) as server:
            with urllib.request.urlopen(server.url, timeout=10) as resp:
                assert resp.status == 200
            raise RuntimeError("a wait timed out")
    assert server.proc is not None and server.proc.poll() is not None
    with pytest.raises(OSError):
        urllib.request.urlopen(server.url, timeout=3)
