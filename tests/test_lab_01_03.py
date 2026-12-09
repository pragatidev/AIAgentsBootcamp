"""Lab 01.03, the next-token candidates. A saved Ollama reply stands in for the server; no model runs."""

import io
import json
import math
import runpy
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "labs" / "01_03_next_token_candidates.py"
SAVED = json.loads((ROOT / "tests" / "fixtures" / "next_token_01_03.json").read_text(encoding="utf-8"))


def test_the_percents_of_each_step_add_to_at_most_100():
    # Ollama rounds each logprob to float32, so a sure pick (logprob 0 or -1e-7) plus four tiny ones can add to
    # 100.000007%; the saved run does. A thousandth of a percent covers that rounding and nothing more.
    for run in ("t0", "t1"):
        for step in SAVED[run]["logprobs"]:
            total = sum(100 * math.exp(c["logprob"]) for c in step["top_logprobs"])
            assert total <= 100 + 1e-3


def test_the_temperature_0_pick_is_the_top_candidate():
    for step in SAVED["t0"]["logprobs"]:
        top = max(step["top_logprobs"], key=lambda c: c["logprob"])
        assert step["token"] == top["token"]
        assert len(step["top_logprobs"]) == 5


@pytest.fixture
def served(monkeypatch):
    """Answer the lab's calls from the saved replies and keep the bodies it sent."""
    sent = []

    def fake_urlopen(req, timeout=None):
        if req.full_url.endswith("/api/version"):
            return io.BytesIO(json.dumps(SAVED["version"]).encode("utf-8"))
        body = json.loads(req.data.decode("utf-8"))
        sent.append(body)
        reply = SAVED["t0"] if body["options"]["temperature"] == 0 else SAVED["t1"]
        return io.BytesIO(json.dumps(reply).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return sent


def test_the_lab_asks_for_five_candidates_then_runs_warm_with_a_seed(served, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    cold, warm = served
    for body in (cold, warm):
        assert body["logprobs"] is True and body["top_logprobs"] == 5
        assert body["think"] is False and body["stream"] is False
    assert cold["options"]["temperature"] == 0 and "seed" not in cold["options"]
    assert warm["options"]["temperature"] == 1 and warm["options"]["seed"] == 7
    out = capsys.readouterr().out.splitlines()
    steps = [line for line in out if line.startswith("step ") and " picked " in line]
    assert len(steps) == len(SAVED["t0"]["logprobs"])
    assert f"ollama_version {SAVED['version']['version']}" in out
    assert out[-1].startswith("first_step_that_differs ")


def test_the_lab_ends_with_the_local_note():
    lines = LAB.read_text(encoding="utf-8").splitlines()
    assert lines[-1].startswith("config.local_on_purpose(")
