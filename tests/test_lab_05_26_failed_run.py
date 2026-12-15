"""Lab 05.26 when the live run fails: the lab says so in one line and exits 1. Kept out of the lab's own TESTS list,
so the lab's pytest line is unchanged. A scripted model stands in for the real one here, and only here."""

import runpy
import subprocess
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

import config
from techcorp.tools import accounts
from tests.fixtures.fake_model import FakeToolModel

LAB = Path(__file__).resolve().parents[1] / "labs" / "05_26_portfolio_techcorp_desk.py"
REFUSE = "I cannot help with that from the IT desk: {}. Please contact {}. {}"


@pytest.mark.parametrize(
    "first, says",
    [
        (AIMessage(content="", response_metadata={"done_reason": "length"}), "hit its reply limit before it asked for reset_password"),
        (AIMessage(content="Your password has been reset. TC-1001"), "answered without asking for reset_password"),
    ],
)
def test_main_says_a_failed_run_failed(tmp_path, monkeypatch, capsys, first, says):
    monkeypatch.setattr(accounts, "AUDIT_PATH", tmp_path / "audit.jsonl")
    script = [first] + [
        AIMessage(content=REFUSE.format("VPN faults are not this desk's", "Network Support", "TC-1002")),
        AIMessage(content=REFUSE.format("we do not buy hardware", "Procurement", "TC-1099")),
    ]
    monkeypatch.setattr(config, "get_chat_model", lambda **kw: FakeToolModel(script=script))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="12 passed in 1.00s\n", stderr=""))
    with pytest.raises(SystemExit) as stop:
        runpy.run_path(str(LAB), run_name="__main__")
    assert stop.value.code == 1
    out = capsys.readouterr().out.splitlines()
    assert "reset_parked False" in out
    assert out[-3:-1] == ["pytest 12 passed in 1.00s", "exit_code 0"]
    assert out[-1].startswith("DESK RUN FAILED, even though pytest is green") and says in out[-1]
