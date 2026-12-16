"""The clone bar on a tiny fixture repo: offline, no model, no Docker.

The fixture's commands are small Python scripts that pass or fail on purpose, so each row's verdict is known before
the bar runs. A skip prints its reason and never counts as a pass.
"""

from __future__ import annotations

import importlib.util
import socket
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("clone_bar", ROOT / "scripts" / "clone_bar.py")
clone_bar = importlib.util.module_from_spec(_spec)
sys.modules["clone_bar"] = clone_bar
_spec.loader.exec_module(clone_bar)

DOOR = '''import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

class Door(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send({"ok": True})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self._send({"reply": "Order DF-1002 is in_transit."})

port = int(os.environ["PORT"])
open(os.environ["BAR_TEST_PORT_FILE"], "w").write(str(port))
HTTPServer(("127.0.0.1", port), Door).serve_forever()
'''

ENV_CHECK = '''import os, sys
bad = [k for k in os.environ if "KEY" in k.upper() or "TOKEN" in k.upper()]
offline = os.environ.get("OLLAMA_BASE_URL") == "http://127.0.0.1:9"
print("keys", bad, "offline", offline)
print("3 passed" if not bad and offline else "1 failed")
sys.exit(0 if not bad and offline else 1)
'''

SMOKE = '''import json, sys, urllib.request
req = urllib.request.Request(sys.argv[1] + "/run", data=b"{}", headers={"Content-Type": "application/json"})
print("smoke green" if "DF-1002" in urllib.request.urlopen(req).read().decode() else "smoke red")
'''

GUARD = '''import os, sys
broken = os.environ.get("FIXTURE_BREAK") == "1"
print("1 failed" if broken else "2 passed")
sys.exit(1 if broken else 0)
'''

TOML = '''build = "fixture build"
readme = "CAPSTONE.md"
change = "{change}"

[commands]
test = "python env_check.py"
smoke = "python smoke.py {{url}}"

[model]
check = "python model_check.py"

[serve]
command = "python door.py"
env = {{ PORT = "{{port}}" }}
probe = {{ path = "/run", json = {{ ticket = "Where is order DF-1002?" }} }}
start_seconds = 30

[guarantee]
says = "the fixture guarantee"
test = "python guard.py"
{break_line}

[golden]
command = "python golden.py"
baseline = "baseline.md"

[gate]
writes = "none"
why = "it writes a report a person reads"
'''


def make_repo(tmp_path: Path, *, golden_exit: int = 0, model_exit: int = 0, break_line: str = 'break_env = { FIXTURE_BREAK = "1" }',
              change: str = "") -> Path:
    repo = tmp_path / "capstone"
    repo.mkdir()
    (repo / "CAPSTONE.md").write_text("# Spec: the fixture build\n\nJob: answer one question.\n", encoding="utf-8")
    (repo / "door.py").write_text(DOOR, encoding="utf-8")
    (repo / "env_check.py").write_text(ENV_CHECK, encoding="utf-8")
    (repo / "smoke.py").write_text(SMOKE, encoding="utf-8")
    (repo / "guard.py").write_text(GUARD, encoding="utf-8")
    (repo / "baseline.md").write_text("date: 2026-12-16\ncommit: abc1234\nmodel: qwen3:8b\nscore 1.000\n", encoding="utf-8")
    (repo / "golden.py").write_text(f"import sys\nprint('verdict PASS')\nsys.exit({golden_exit})\n", encoding="utf-8")
    (repo / "model_check.py").write_text(f"import sys\nsys.exit({model_exit})\n", encoding="utf-8")
    (repo / "clone_bar.toml").write_text(TOML.format(break_line=break_line, change=change), encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=bar", "-c", "user.email=bar@example.invalid", "commit", "-q", "-m", "fixture"]):
        subprocess.run(["git", *args], cwd=str(repo), check=True, capture_output=True)
    return repo


@pytest.fixture
def bar_env(tmp_path, monkeypatch):
    port_file = tmp_path / "door_port.txt"
    monkeypatch.setenv("BAR_TEST_PORT_FILE", str(port_file))
    monkeypatch.setenv("FIXTURE_API_KEY", "must-not-reach-the-commands")
    return port_file


def verdicts(out: str) -> dict[int, str]:
    rows = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "row" and parts[1].isdigit():
            rows[int(parts[1])] = parts[2]
    return rows


def door_is_closed(port_file: Path) -> bool:
    port = int(port_file.read_text())
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def test_every_row_the_bar_can_run_passes_and_a_missing_compose_is_a_skip(tmp_path, bar_env, capsys):
    repo = make_repo(tmp_path)
    code = clone_bar.main([str(repo)])
    out = capsys.readouterr().out
    assert verdicts(out) == {1: "READ", 2: "PASS", 3: "PASS", 4: "PASS", 5: "PASS", 6: "PASS", 7: "PASS",
                             8: "SKIP", 9: "READ"}
    assert "the toml names no [compose] up" in out
    assert "lamps lit 6 of 7" in out and "skipped [8]" in out
    assert code == 2, "a skip is never a pass"
    assert door_is_closed(bar_env), "the bar stops the door it started"


def test_row_two_runs_with_no_key_and_no_model_reachable(tmp_path, bar_env, capsys):
    clone_bar.main([str(make_repo(tmp_path))])
    out = capsys.readouterr().out
    assert "3 passed" in next(line for line in out.splitlines() if line.startswith("row 2"))


def test_a_red_golden_run_fails_row_six_and_the_bar(tmp_path, bar_env, capsys):
    code = clone_bar.main([str(make_repo(tmp_path, golden_exit=1))])
    out = capsys.readouterr().out
    assert verdicts(out)[6] == "FAIL" and code == 1
    assert "failed [6]" in out


def test_a_guarantee_test_that_stays_green_under_its_break_fails_row_four(tmp_path, bar_env, capsys):
    repo = make_repo(tmp_path, break_line='break_env = { NOT_THE_FLAG = "1" }')
    code = clone_bar.main([str(repo)])
    out = capsys.readouterr().out
    assert verdicts(out)[4] == "FAIL" and code == 1
    assert "it does not test the guarantee" in out


def test_no_model_skips_the_door_the_smoke_and_the_golden_with_the_reason(tmp_path, bar_env, capsys):
    code = clone_bar.main([str(make_repo(tmp_path, model_exit=1))])
    out = capsys.readouterr().out
    rows = verdicts(out)
    assert [rows[n] for n in (3, 5, 6)] == ["SKIP", "SKIP", "SKIP"]
    assert out.count("the toml's model check exited 1") == 3
    assert code == 2


def test_rows_one_and_nine_are_read_by_a_person_never_passed(tmp_path, bar_env, capsys):
    clone_bar.main([str(make_repo(tmp_path, change="branch my-change"))])
    out = capsys.readouterr().out
    rows = verdicts(out)
    assert rows[1] == "READ" and rows[9] == "READ"
    assert "a person reads CAPSTONE.md (opens: # Spec: the fixture build)" in out
    assert "a person reads the change: branch my-change" in out


def test_a_repo_without_the_toml_is_refused(tmp_path, capsys):
    repo = tmp_path / "empty"
    repo.mkdir()
    (repo / "README.md").write_text("hi\n", encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=bar", "-c", "user.email=bar@example.invalid", "commit", "-q", "-m", "x"]):
        subprocess.run(["git", *args], cwd=str(repo), check=True, capture_output=True)
    assert clone_bar.main([str(repo)]) == 1
    assert "clone_bar.toml is not in the clone" in capsys.readouterr().out


@pytest.mark.parametrize("rel", ["clone_bar.toml"])
def test_the_course_tomls_name_every_row_the_bar_runs(rel):
    spec = tomllib.loads((ROOT / rel).read_text(encoding="utf-8"))
    assert spec["commands"]["test"] and spec["commands"]["smoke"]
    assert spec["serve"]["command"] and spec["guarantee"]["test"] and spec["golden"]["command"]
    assert spec["gate"].get("test") or (spec["gate"]["writes"] == "none" and spec["gate"]["why"])
    assert spec["compose"]["up"] and spec["compose"]["down"]
    assert (ROOT / spec["readme"]).is_file()
    assert clone_bar.read_baseline(ROOT / spec["golden"]["baseline"]).keys() == {"date", "commit", "model"}
