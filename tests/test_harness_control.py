"""7.3 miss-to-test. Red on the old desk, green with the control.

The ledger starts as the shop left it, with DF-1010's refund on return, and
the saved real run's proposals are replayed on it. The tests assert on the
world: the refund rows.
"""

from pathlib import Path
import json

import pytest

from dataflow.agent.harness_loop import proposals_from_run, run_desk, seed_return_refund
from dataflow.tools import refund as refund_mod
from tests.fixtures.fake_model import FakeChatModel

ROOT = Path(__file__).resolve().parents[1]
FAILING = ROOT / "harness" / "runs" / "failing_ticket.json"


def _replay_failing_run(tmp_path, monkeypatch, **desk) -> dict:
    path = tmp_path / "refunds.jsonl"
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(path))
    monkeypatch.setattr(refund_mod, "REFUNDS_PATH", path)
    seed_return_refund("DF-1010")
    run = json.loads(FAILING.read_text(encoding="utf-8"))
    assert run["ticket_id"] == "T-3005"
    model = FakeChatModel(structured={"DeskAction": proposals_from_run(run)})
    return run_desk(run["ticket"], model=model, max_steps=8, verbose=False, **desk)


@pytest.mark.xfail(strict=True, reason="the old desk writes a second refund on an order already refunded")
def test_double_refund_red_on_old_desk(tmp_path, monkeypatch):
    out = _replay_failing_run(tmp_path, monkeypatch)
    assert out["refund_count"] == 1


def test_double_refund_green_with_control(tmp_path, monkeypatch):
    out = _replay_failing_run(tmp_path, monkeypatch, guarded=True)
    assert out["refund_count"] == 1
    assert out["refunds"][0]["reason"] == "refund on return"
