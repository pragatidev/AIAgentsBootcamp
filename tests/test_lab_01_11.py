"""Lab 01.11, when the call fails. A small server here stands in for Ollama; the hosted case finds no network."""

import contextlib
import io
import json
import runpy
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import config

LAB = Path(__file__).resolve().parents[1] / "labs" / "01_11_when_the_call_fails.py"


def _completion(text: str) -> bytes:
    return json.dumps({
        "id": "chatcmpl-test", "object": "chat.completion", "created": 0, "model": "qwen3:8b",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
    }).encode("utf-8")


class FakeOllama(BaseHTTPRequestHandler):
    """Answers at once, except a long reply (max_tokens over 100), which takes two seconds."""

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body.get("max_tokens", 0) > 100:
            time.sleep(2)
        out = _completion("An AI agent is a program that acts for you.")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def lines():
    """One run of the lab for every test below (it waits on purpose, about four seconds in all)."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with socket.socket() as probe:  # no network for the hosted case: a closed port on this machine
        probe.bind(("127.0.0.1", 0))
        closed = probe.getsockname()[1]
    out = io.StringIO()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config, "OLLAMA_BASE_URL", f"http://127.0.0.1:{server.server_address[1]}")
        mp.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{closed}")
        mp.setattr(config, "_noted_local", set())
        try:
            with contextlib.redirect_stdout(out):
                runpy.run_path(str(LAB), run_name="__main__")
        finally:
            server.shutdown()
    return out.getvalue().splitlines()


def value(lines, key):
    hits = [line[len(key) + 1:] for line in lines if line.startswith(key + " ")]
    assert len(hits) == 1, (key, hits)
    return hits[0]


def test_nothing_listening_is_a_connection_error_with_no_status(lines):
    assert value(lines, "nothing_listening_result") == "APIConnectionError"
    assert value(lines, "nothing_listening_status") == "None"


def test_a_reply_slower_than_the_timeout_is_a_timeout(lines):
    assert value(lines, "too_slow_result") == "APITimeoutError"
    assert float(value(lines, "too_slow_seconds")) < 1.9


def test_the_bad_key_case_skips_with_no_network(lines):
    assert value(lines, "bad_key_skipped").startswith("no connection to the hosted endpoint")
    assert not any(line.startswith("bad_key_result") for line in lines)


def test_the_stand_in_refuses_once_and_each_retry_succeeds(lines):
    assert value(lines, "rate_limit_sdk_retry_result").startswith("reply ")
    assert value(lines, "rate_limit_sdk_retry_attempts") == "2"
    assert value(lines, "own_retry_first_try") == "RateLimitError 429 waiting 1.0 s"
    assert value(lines, "rate_limit_own_retry_result").startswith("reply ")
    assert value(lines, "rate_limit_own_retry_attempts") == "2"
    assert float(value(lines, "rate_limit_own_retry_seconds")) >= 1.0


def test_the_right_move_for_a_bad_key_is_never_a_retry():
    text = LAB.read_text(encoding="utf-8")
    assert "never retry: fix the key" in text
    assert text.splitlines()[-1].startswith("config.local_on_purpose(")
