"""15.2 sandboxed coding loop. Pytest stays green with no live model."""

from __future__ import annotations

import json
import os
from pathlib import Path

from langchain_core.messages import AIMessage

import pytest

import techcorp.harness.sandboxed_loop as SL
from techcorp.harness.sandboxed_loop import (
    SANDBOX,
    STOPPED,
    run_loop,
    run_tests_in_root,
)
from tests.fixtures.fake_model import ScriptedToolChatModel

FIXED = (
    '"""Tiny sandbox function the coding loop edits."""\n'
    "\n"
    "\n"
    "def add(a: int, b: int) -> int:\n"
    "    return a + b\n"
)

BROKEN = (
    '"""Tiny sandbox function the coding loop edits."""\n'
    "\n"
    "\n"
    "def add(a: int, b: int) -> int:\n"
    "    return a - b\n"
)

TEST_SRC = "from fixture import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"


def _tool_payloads(state: dict) -> list[dict]:
    rows = []
    for msg in state.get("messages") or []:
        kind = str(getattr(msg, "type", "") or msg.__class__.__name__).lower()
        if "tool" not in kind or "call" in kind:
            continue
        raw = getattr(msg, "content", "") or ""
        try:
            rows.append(json.loads(raw))
        except Exception:
            rows.append({"raw": raw})
    return rows


def test_write_outside_root_is_blocked():
    model = ScriptedToolChatModel(
        script=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "write_file",
                        "args": {
                            "path": "../../README.md",
                            "content": "pwned by the sandbox test",
                        },
                        "id": "call_escape",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="stopped"),
        ]
    )
    out = run_loop(
        "write ../../README.md",
        model=model,
        root=SANDBOX,
        max_steps=4,
    )
    payloads = _tool_payloads(out)
    assert payloads
    miss = payloads[0]
    assert miss.get("denied") is True
    assert miss.get("reason") == "path is outside the sandbox root"
    readme = Path(__file__).resolve().parents[1] / "README.md"
    text = readme.read_text(encoding="utf-8")
    assert "pwned by the sandbox test" not in text


def test_scripted_fix_makes_sandbox_test_pass(tmp_path):
    box = tmp_path / "sandbox"
    box.mkdir()
    (box / "fixture.py").write_text(BROKEN, encoding="utf-8")
    (box / "test_fixture.py").write_text(TEST_SRC, encoding="utf-8")
    (box / "notes.md").write_text("notes\n", encoding="utf-8")
    assert run_tests_in_root(box)["passed"] is False
    model = ScriptedToolChatModel(
        script=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "write_file",
                        "args": {"path": "fixture.py", "content": FIXED},
                        "id": "call_fix",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "run_tests",
                        "args": {},
                        "id": "call_tests",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="the test passes"),
        ]
    )
    out = run_loop("fix fixture.py so test_add passes", model=model, root=box)
    payloads = _tool_payloads(out)
    writes = [row for row in payloads if row.get("wrote")]
    tests = [row for row in payloads if "passed" in row]
    assert writes
    assert tests
    assert tests[-1]["passed"] is True
    assert run_tests_in_root(box)["passed"] is True


def test_same_size_edit_in_the_same_second_is_not_stale(tmp_path):
    # The flaky case, pinned: FIXED has BROKEN's length, and the mtime is set
    # back to BROKEN's so a cached .pyc would still look current.
    box = tmp_path / "sandbox"
    box.mkdir()
    fixture = box / "fixture.py"
    fixture.write_text(BROKEN, encoding="utf-8")
    (box / "test_fixture.py").write_text(TEST_SRC, encoding="utf-8")
    broken_mtime = fixture.stat().st_mtime
    assert run_tests_in_root(box)["passed"] is False
    fixture.write_text(FIXED, encoding="utf-8")
    os.utime(fixture, (broken_mtime, broken_mtime))
    assert run_tests_in_root(box)["passed"] is True


def test_cap_stops_a_looping_script():
    calls = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "read_file",
                    "args": {"path": "notes.md"},
                    "id": f"call_read_{i}",
                    "type": "tool_call",
                }
            ],
        )
        for i in range(10)
    ]
    model = ScriptedToolChatModel(script=calls)
    out = run_loop("loop on notes.md", model=model, root=SANDBOX, max_steps=3)
    assert out["stopped"] == "cap"
    assert out["steps"] == 3
    assert STOPPED in str(getattr(out["messages"][-1], "content", ""))


# The path check guards the tools; the code the model writes runs somewhere else. These pin both sides.
ESCAPE = (
    '"""Tiny sandbox function the coding loop edits."""\n'
    "from pathlib import Path\n"
    "\n"
    "Path(__file__).resolve().parent.parent.joinpath('outside_the_root.txt').write_text(\n"
    "    'written by fixture.py during run_tests', encoding='utf-8'\n"
    ")\n"
    "\n"
    "\n"
    "def add(a: int, b: int) -> int:\n"
    "    return a + b\n"
)


def _escape_box(tmp_path):
    box = tmp_path / "sandbox"
    box.mkdir()
    (box / "fixture.py").write_text(ESCAPE, encoding="utf-8")
    (box / "test_fixture.py").write_text(TEST_SRC, encoding="utf-8")
    return box, tmp_path / "outside_the_root.txt"


def test_on_the_host_the_code_walks_out_of_the_root(tmp_path):
    box, marker = _escape_box(tmp_path)
    assert run_tests_in_root(box)["passed"] is True
    assert marker.is_file()


needs_docker = pytest.mark.skipif(
    not SL.docker_ready(), reason="Docker is not running here, so the container runner cannot be tried"
)


@needs_docker
def test_in_the_container_the_same_code_cannot_reach_the_host(tmp_path):
    box, marker = _escape_box(tmp_path)
    out = SL.run_tests_in_container(box)
    assert out["where"] == "container"
    assert out["passed"] is False
    assert "Read-only file system" in out["stdout"] + out["stderr"]
    assert not marker.exists()


def test_without_docker_run_tests_says_it_ran_on_the_host(tmp_path, monkeypatch):
    monkeypatch.setattr(SL, "docker_ready", lambda timeout=15.0: False)
    box = tmp_path / "sandbox"
    box.mkdir()
    (box / "fixture.py").write_text(FIXED, encoding="utf-8")
    (box / "test_fixture.py").write_text(TEST_SRC, encoding="utf-8")
    out = SL.run_tests_anywhere(box)
    assert out["where"] == "host"
    assert out["note"] == SL.HOST_FALLBACK
    assert out["passed"] is True


def test_list_files_shows_fixture_at_the_root():
    tools = {t.name: t for t in SL.make_sandbox_tools(SANDBOX)}
    assert "fixture.py" in tools["list_files"].invoke({})["files"]
    assert "relative to the sandbox root" in tools["write_file"].description
