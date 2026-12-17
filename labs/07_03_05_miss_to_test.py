# %% [markdown]
# Write the test that fails, then passes after the control.
#
# When this works, pytest shows red then green and the failure log
# entry is closed. The first assertion checks a log string the control
# never prints; the fix asserts on the refund count.

# %%
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

import config

test_path = root / "tests" / "test_harness_control.py"
log_path = root / "harness" / "failure_log.md"
print("model", config.chat_model_id())
print("test_path", test_path.as_posix())
committed_test = test_path.read_text(encoding="utf-8") if test_path.is_file() else ""
committed_log = log_path.read_text(encoding="utf-8") if log_path.is_file() else ""

WRONG = '''"""Wrong assertion: a log string the control never prints."""

def test_double_refund_green_with_control():
    log = "desk finished"
    # This string is never printed by the control, so the test passes
    # even on the old desk that refunds twice.
    assert "refund_control_ok" not in log
'''

# %%
print("cell", 1)
print("writing_wrong_assertion")
test_path.write_text(WRONG, encoding="utf-8")
wrong_run = subprocess.run(
    [
        sys.executable,
        "-m",
        "pytest",
        str(test_path),
        "-q",
        "--override-ini",
        "addopts=",
    ],
    cwd=str(root),
    capture_output=True,
    text=True,
    encoding="utf-8",
)
print("wrong_exit", wrong_run.returncode)
print("wrong_stdout")
print(wrong_run.stdout)
print("wrong_stderr")
print(wrong_run.stderr)
print("passed_for_the_wrong_reason", wrong_run.returncode == 0)

# %%
print("cell", 2)
print("writing_refund_count_tests")
GOOD = test_path.read_text(encoding="utf-8")  # placeholder, replaced below
GOOD = r'''"""7.3 miss-to-test. Red on the old desk, green with the control.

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
'''
test_path.write_text(GOOD, encoding="utf-8")
print("wrote_good_tests", test_path.as_posix())

good_run = subprocess.run(
    [
        sys.executable,
        "-m",
        "pytest",
        str(test_path),
        "-q",
        "--override-ini",
        "addopts=",
    ],
    cwd=str(root),
    capture_output=True,
    text=True,
    encoding="utf-8",
)
print("good_exit", good_run.returncode)
print("good_stdout")
print(good_run.stdout)
print("good_stderr")
print(good_run.stderr)

# %%
print("cell", 3)
import re

CLOSE = "closed by: the repeat block before issue_refund and tests/test_harness_control.py"
text = log_path.read_text(encoding="utf-8")
first, sep, rest = text.partition("## lookalike")
# The T-3005 entry as the failure log lab left it: closed by is empty.
first = re.sub(r"(?m)^closed by:.*$", "closed by:", first, count=1)
print("open_entry")
print(first.strip())
first = first.replace("closed by:", CLOSE, 1)
log_path.write_text(first + sep + rest, encoding="utf-8")
print("closed_entry")
print(first.strip())

# %% [markdown]
# restore the committed copies so the repo stays clean; delete this cell to keep yours

# %%
print("cell", "restore")
if committed_test:
    test_path.write_text(committed_test, encoding="utf-8")
if committed_log:
    log_path.write_text(committed_log, encoding="utf-8")
print("restored_committed_files", bool(committed_test and committed_log))
