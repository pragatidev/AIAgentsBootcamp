"""The clone bar: what a stranger runs on your capstone, on a fresh clone, with none of your context.

    python scripts/clone_bar.py <repo path or URL>
    python scripts/clone_bar.py <repo path or URL> --toml research_agent/clone_bar.toml

It clones the repo into a temporary folder, reads clone_bar.toml there, runs rows 2 to 8 and prints nine rows. Rows 1
and 9 are for a person to read: the bar names the file and the change, it never passes them. A row the bar cannot run
on this machine (no model answering, no Docker) prints SKIP with the reason, and a skip is never a pass.

    1  the README opens with the spec and the clone-to-green steps     a person reads it
    2  the tests pass on the fresh clone: no key, no .env, no model    [commands] test
    3  the door answers: GET health, then one POST on the real model   [serve]
    4  the guarantee: its offline test passes, and fails without it    [guarantee]
    5  a smoke on the real model, through the door                     [commands] smoke
    6  a golden set scored against a committed baseline                [golden]
    7  every write parks for a named person, or the spec says none     [gate]
    8  a container: compose up, then the smoke against it              [compose]
    9  one change of your own, through every ring                      a person reads it

A command is a line of text. A leading "python" runs on this interpreter (or the fresh venv's), {url} is the door's
address and {port} its port. Every command runs in the clone with no key in its environment and tracing off. The bar
stops everything it started, the door and the compose stack, whatever happens. Exit 0 when rows 2 to 8 all pass, 1
when any row fails, 2 when none fails but some were skipped.

--fresh-venv makes a new virtual environment in the clone and installs requirements.txt into it first: minutes, not
seconds, and the honest test of a fresh machine. Without it the bar uses the interpreter you run it with.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROWS = {
    1: "README opens with the spec and the steps",
    2: "tests pass: no key, no .env, no model",
    3: "the door: health and one POST",
    4: "the guarantee, and its test goes red without it",
    5: "smoke on the real model, through the door",
    6: "golden set against a committed baseline",
    7: "every write parks for a named person",
    8: "container: compose up, then the smoke",
    9: "one change of your own, through every ring",
}
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD", re.IGNORECASE)
NO_MODEL_URL = "http://127.0.0.1:9"  # a closed port: row 2 runs with no model reachable
TAIL = 12


@dataclass
class Row:
    n: int
    verdict: str  # PASS, FAIL, SKIP or READ
    detail: str


def clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """This environment with every key, token, secret and password name removed, and tracing off."""
    env = {k: v for k, v in os.environ.items() if not SECRET_NAME.search(k)}
    env.update(
        {
            "LANGSMITH_TRACING": "false",
            "LANGCHAIN_TRACING_V2": "false",
            "LANGCHAIN_TRACING": "false",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
        }
    )
    env.update(extra or {})
    return env


def fill(text: str, values: dict[str, str]) -> str:
    for name, value in values.items():
        text = text.replace("{" + name + "}", value)
    return text


def argv_for(command: str, python: str, values: dict[str, str]) -> list[str]:
    parts = shlex.split(fill(command, values), posix=os.name != "nt")
    parts = [p[1:-1] if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]
    if parts and parts[0] == "python":
        parts[0] = python
    return parts


def run(command: str, cwd: Path, python: str, values: dict[str, str], env: dict[str, str], log: Path,
        timeout: float) -> tuple[int, float, str]:
    """Run one command to the end. Returns (exit code, seconds, its output's last lines)."""
    start = time.perf_counter()
    with log.open("a", encoding="utf-8") as out:
        out.write("$ " + fill(command, values) + "\n")
        out.flush()
        try:
            code = subprocess.run(argv_for(command, python, values), cwd=str(cwd), env=env, stdout=out,
                                  stderr=subprocess.STDOUT, timeout=timeout, check=False).returncode
        except subprocess.TimeoutExpired:
            out.write(f"\nclone_bar: stopped after {timeout:.0f} s\n")
            code = 124
        except FileNotFoundError as exc:
            out.write(f"\nclone_bar: could not start: {exc}\n")
            code = 127
        out.write(f"\nexit {code}\n")
    seconds = time.perf_counter() - start
    lines = [ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    return code, seconds, "\n".join(lines[-TAIL:])


def last_line(tail: str, pattern: str = r"passed|failed|error") -> str:
    for line in reversed(tail.splitlines()):
        if re.search(pattern, line, re.IGNORECASE) and not line.startswith("exit "):
            return line.strip(" =")
    return tail.splitlines()[-2].strip() if len(tail.splitlines()) > 1 else tail.strip()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http(method: str, url: str, body: dict | None = None, timeout: float = 30) -> tuple[int, str]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")
    except OSError as exc:
        return 0, type(exc).__name__ + ": " + str(exc)


def wait_for(url: str, seconds: float, proc: subprocess.Popen | None = None) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if proc is not None and proc.poll() is not None:
            return False
        if http("GET", url, timeout=3)[0] == 200:
            return True
        time.sleep(0.5)
    return False


def stop(proc: subprocess.Popen | None) -> None:
    """Stop a process and every child it started (a venv's python.exe starts the real interpreter as a child)."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def model_answers(clone: Path, python: str, env: dict[str, str], spec: dict) -> tuple[bool, str]:
    """Does the model config.py names answer here? The toml may name its own check instead."""
    check = (spec.get("model") or {}).get("check")
    if check:
        code = subprocess.run(argv_for(check, python, {}), cwd=str(clone), env=env, capture_output=True,
                              check=False).returncode
        return code == 0, "the toml's model check " + ("answered" if code == 0 else f"exited {code}")
    probe = subprocess.run(
        [python, "-c", "import config; print(config.OLLAMA_BASE_URL); print(config.chat_model_id())"],
        cwd=str(clone), env=env, capture_output=True, text=True, encoding="utf-8", check=False,
    )
    lines = probe.stdout.split()
    if probe.returncode != 0 or len(lines) < 2:
        return False, "config.py did not name a model"
    base, model = lines[0].rstrip("/"), lines[-1]
    status, body = http("GET", base + "/api/tags", timeout=5)
    if status != 200:
        return False, "no model answered at " + base
    names = {m.get("name", "") for m in json.loads(body).get("models", [])}
    if model not in names and model + ":latest" not in names:
        return False, model + " is not pulled at " + base
    return True, model + " at " + base


def docker_answers() -> tuple[bool, str]:
    if shutil.which("docker") is None:
        return False, "docker is not installed"
    probe = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True,
                           check=False)
    if probe.returncode != 0:
        return False, "the Docker engine did not answer"
    return True, "docker " + probe.stdout.strip()


def committed(clone: Path, rel: str) -> bool:
    return bool(subprocess.run(["git", "ls-files", "--error-unmatch", rel], cwd=str(clone), capture_output=True,
                               check=False).returncode == 0)


def read_baseline(path: Path) -> dict[str, str]:
    found = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.match(r"^\s*(date|commit|model)\s*:\s*(\S.*)$", line, re.IGNORECASE)
        if match and match.group(1).lower() not in found:
            found[match.group(1).lower()] = match.group(2).strip()
    return found


def bar(source: str, toml_rel: str, python: str | None, fresh_venv: bool, keep: bool, branch: str | None,
        work: Path) -> int:
    clone = work / "repo"
    logs = work / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    cmd = ["git", "clone", "--quiet"] + (["--branch", branch] if branch else []) + [source, str(clone)]
    cloned = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if cloned.returncode != 0:
        print("clone_bar: git clone failed:", cloned.stderr.strip())
        return 1
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(clone), capture_output=True, text=True,
                          check=False).stdout.strip()
    toml_path = clone / toml_rel
    if not toml_path.is_file():
        print(f"clone_bar: {toml_rel} is not in the clone at {head}. Write it and commit it: the bar reads only "
              "what a stranger's clone has.")
        return 1
    spec = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    commands = spec.get("commands") or {}
    timeouts = {k: float(v) for k, v in (spec.get("timeouts") or {}).items()}
    python = python or sys.executable
    if fresh_venv:
        start = time.perf_counter()
        print("fresh venv: making one in the clone and installing requirements.txt (minutes)", flush=True)
        subprocess.run([python, "-m", "venv", str(clone / ".venv")], check=True)
        python = str(clone / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
        code, _, tail = run("python -m pip install -q -r requirements.txt", clone, python, {}, clean_env(),
                            logs / "venv.txt", 3600)
        print(f"fresh venv: exit {code} in {time.perf_counter() - start:.0f} s", flush=True)
        if code != 0:
            print(tail)
            return 1
    version = subprocess.run([python, "--version"], capture_output=True, text=True, check=False).stdout.strip()
    print(f"clone_bar  {source}  commit {head}  toml {toml_rel}  build {spec.get('build', '?')}")
    print(f"clone_bar  {version}  temp {work}")
    rows: dict[int, Row] = {}

    def say(row: Row) -> None:
        rows[row.n] = row
        print(f"row {row.n}  {row.verdict:<4}  {ROWS[row.n]:<46}  {row.detail}", flush=True)

    readme = spec.get("readme") or "CAPSTONE.md"
    first = ""
    if (clone / readme).is_file():
        first = next((ln.strip() for ln in (clone / readme).read_text(encoding="utf-8").splitlines() if ln.strip()), "")
        say(Row(1, "READ", f"a person reads {readme} (opens: {first[:60]})"))
    else:
        say(Row(1, "FAIL", f"{readme} is not in the clone"))

    offline = clean_env({"OLLAMA_BASE_URL": NO_MODEL_URL, "OLLAMA_HOST": NO_MODEL_URL})
    if commands.get("test"):
        code, secs, tail = run(commands["test"], clone, python, {}, offline, logs / "row2_test.txt",
                               timeouts.get("test", 3600))
        say(Row(2, "PASS" if code == 0 else "FAIL", f"{last_line(tail)} ({secs:.0f} s, exit {code})"))
    else:
        say(Row(2, "FAIL", "the toml names no [commands] test"))

    guarantee = spec.get("guarantee") or {}
    if guarantee.get("test"):
        code, secs, tail = run(guarantee["test"], clone, python, {}, offline, logs / "row4_guarantee.txt",
                               timeouts.get("guarantee", 900))
        if code != 0:
            say(Row(4, "FAIL", f"the guarantee's test is red: {last_line(tail)} (exit {code})"))
        elif guarantee.get("break_env"):
            broken = dict(offline, **{k: str(v) for k, v in guarantee["break_env"].items()})
            bcode, _, btail = run(guarantee["test"], clone, python, {}, broken, logs / "row4_break.txt",
                                  timeouts.get("guarantee", 900))
            flag = " ".join(f"{k}={v}" for k, v in guarantee["break_env"].items())
            if bcode != 0:
                say(Row(4, "PASS", f"{guarantee.get('says', 'the guarantee')}: green, and red with {flag} "
                                   f"({last_line(btail)})"))
            else:
                say(Row(4, "FAIL", f"the test stays green with {flag}: it does not test the guarantee"))
        else:
            say(Row(4, "PASS", f"{guarantee.get('says', 'the guarantee')}: green ({last_line(tail)}); red without "
                               "it not checked: the toml names no break_env"))
    else:
        say(Row(4, "FAIL", "the toml names no [guarantee] test"))

    gate = spec.get("gate") or {}
    if str(gate.get("writes", "")).strip().lower() == "none":
        why = str(gate.get("why") or "").strip()
        say(Row(7, "PASS" if why else "FAIL", ("no write, and the spec says why: " + why) if why
                else "writes = none, with no why"))
    elif gate.get("test"):
        code, secs, tail = run(gate["test"], clone, python, {}, offline, logs / "row7_gate.txt",
                               timeouts.get("gate", 900))
        say(Row(7, "PASS" if code == 0 else "FAIL", f"{gate.get('writes', 'writes park')}: {last_line(tail)}"))
    else:
        say(Row(7, "FAIL", "the toml names no [gate] writes or test"))

    live = clean_env()
    up, why_not = model_answers(clone, python, live, spec)
    serve = spec.get("serve") or {}
    door: subprocess.Popen | None = None
    try:
        if not up:
            for n in (3, 5, 6):
                say(Row(n, "SKIP", why_not))
        elif not serve.get("command"):
            say(Row(3, "FAIL", "the toml names no [serve] command"))
            say(Row(5, "SKIP", "no door to smoke"))
            say(Row(6, "SKIP", "no door"))
        else:
            port = str(free_port())
            url = f"http://127.0.0.1:{port}"
            values = {"port": port, "url": url}
            env = dict(live, **{k: fill(str(v), values) for k, v in (serve.get("env") or {}).items()})
            log = (logs / "row3_door.txt").open("w", encoding="utf-8")
            door = subprocess.Popen(argv_for(serve["command"], python, values), cwd=str(clone), env=env, stdout=log,
                                    stderr=subprocess.STDOUT)
            health = serve.get("health", "/health")
            start = time.perf_counter()
            if not wait_for(url + health, float(serve.get("start_seconds", 120)), door):
                say(Row(3, "FAIL", f"GET {health} never answered 200 (exit {door.poll()})"))
                say(Row(5, "SKIP", "no door to smoke"))
            else:
                probe = serve.get("probe") or {}
                status, body = http("POST", url + probe.get("path", "/run"), probe.get("json") or {},
                                    timeout=float(probe.get("seconds", 300)))
                secs = time.perf_counter() - start
                ok = status == 200 and body.strip() not in ("", "{}", "null")
                say(Row(3, "PASS" if ok else "FAIL",
                        f"GET {health} 200, POST {probe.get('path', '/run')} {status} ({secs:.0f} s): {body[:70]!r}"))
                if commands.get("smoke"):
                    code, secs, tail = run(commands["smoke"], clone, python, values, live, logs / "row5_smoke.txt",
                                           timeouts.get("smoke", 900))
                    say(Row(5, "PASS" if code == 0 else "FAIL",
                            f"{last_line(tail, r'smoke|green|red|pass|fail')} ({secs:.0f} s, exit {code})"))
                else:
                    say(Row(5, "FAIL", "the toml names no [commands] smoke"))
            golden = spec.get("golden") or {}
            if golden.get("command"):
                code, secs, tail = run(golden["command"], clone, python, values, live, logs / "row6_golden.txt",
                                       timeouts.get("golden", 3600))
                base_rel = str(golden.get("baseline") or "")
                facts = read_baseline(clone / base_rel) if base_rel and (clone / base_rel).is_file() else {}
                missing = [k for k in ("date", "commit", "model") if k not in facts]
                if not base_rel or not committed(clone, base_rel):
                    say(Row(6, "FAIL", f"the baseline {base_rel or '(none named)'} is not committed"))
                elif missing:
                    say(Row(6, "FAIL", f"{base_rel} does not name its {', '.join(missing)}"))
                else:
                    head_line = f"baseline {facts['date']} {facts['commit']} {facts['model']}"
                    say(Row(6, "PASS" if code == 0 else "FAIL",
                            f"{last_line(tail, r'verdict|score|pass|fail')} ({secs:.0f} s, exit {code}); {head_line}"))
            else:
                say(Row(6, "FAIL", "the toml names no [golden] command"))
    finally:
        stop(door)

    compose = spec.get("compose") or {}
    docker_up, docker_why = docker_answers()
    if not compose.get("up"):
        say(Row(8, "SKIP", "the toml names no [compose] up"))
    elif not docker_up:
        say(Row(8, "SKIP", docker_why))
    elif not up:
        say(Row(8, "SKIP", why_not))
    else:
        project = os.environ.get("COMPOSE_PROJECT_NAME") or "clonebar" + head
        cenv = dict(live, COMPOSE_PROJECT_NAME=project, **{k: str(v) for k, v in (compose.get("env") or {}).items()})
        url = str(compose.get("url") or "http://127.0.0.1:8000")
        values = {"url": url, "port": url.rsplit(":", 1)[-1].strip("/")}
        try:
            code, secs, tail = run(compose["up"], clone, python, values, cenv, logs / "row8_compose.txt",
                                   timeouts.get("compose", 3600))
            if code != 0:
                say(Row(8, "FAIL", f"compose up exited {code}: {tail.splitlines()[-2] if tail else ''}"))
            elif not wait_for(url + str(compose.get("health", "/health")), float(compose.get("start_seconds", 180))):
                say(Row(8, "FAIL", f"the container never answered {url}{compose.get('health', '/health')}"))
            elif commands.get("smoke"):
                scode, ssecs, stail = run(commands["smoke"], clone, python, values, live, logs / "row8_smoke.txt",
                                          timeouts.get("smoke", 900))
                say(Row(8, "PASS" if scode == 0 else "FAIL",
                        f"project {project}, up in {secs:.0f} s; smoke against it: "
                        f"{last_line(stail, r'smoke|green|red|pass|fail')} (exit {scode})"))
            else:
                say(Row(8, "FAIL", "the toml names no [commands] smoke to run against the container"))
        finally:
            if compose.get("down"):
                run(compose["down"], clone, python, values, cenv, logs / "row8_compose.txt", 600)

    change = str(spec.get("change") or "").strip()
    say(Row(9, "READ", ("a person reads the change: " + change) if change else
            "no change named yet: put its commit or branch in the toml's change line"))

    print()
    print("scorecard", head)
    for n in range(1, 10):
        print(f"  row {n}  {rows[n].verdict:<4}  {ROWS[n]}")
    scored = [rows[n] for n in range(2, 9)]
    lit = sum(r.verdict == "PASS" for r in scored)
    failed = [r.n for r in scored if r.verdict == "FAIL"]
    skipped = [r.n for r in scored if r.verdict == "SKIP"]
    print("lamps " + " ".join(f"{n}:{'on' if rows[n].verdict == 'PASS' else rows[n].verdict.lower()}"
                              for n in range(1, 10)))
    print(f"lamps lit {lit} of 7 rows the bar runs passed; failed {failed or 'none'}; skipped {skipped or 'none'}; "
          "rows 1 and 9: a person reads them")
    print("logs", logs if keep else "(removed; run with --keep to read them)")
    if failed:
        for n in failed:
            for log in sorted(logs.glob(f"row{n}_*.txt")):
                print(f"--- {log.name}, last lines")
                lines = [ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
                print("\n".join(lines[-TAIL:]))
        return 1
    return 2 if skipped else 0


def remove(path: Path) -> None:
    """Remove the temporary folder; git marks its object files read-only on Windows."""
    def unlock(func, name, _exc):
        os.chmod(name, 0o700)
        func(name)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=unlock)
    else:
        shutil.rmtree(path, onerror=unlock)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the clone bar on a fresh clone of a capstone repo.")
    parser.add_argument("repo", help="a repo path or URL, cloned fresh into a temporary folder")
    parser.add_argument("--toml", default="clone_bar.toml", help="the bar's file, relative to the repo root")
    parser.add_argument("--branch", default=None, help="clone this branch instead of the default one")
    parser.add_argument("--python", default=None, help="the interpreter for the commands (default: this one)")
    parser.add_argument("--fresh-venv", action="store_true", help="a new venv in the clone, requirements.txt installed")
    parser.add_argument("--keep", action="store_true", help="keep the temporary clone and the logs")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")
    source = args.repo
    if Path(source).exists():
        source = Path(source).resolve().as_posix()
    work = Path(tempfile.mkdtemp(prefix="clone-bar-"))
    try:
        return bar(source, args.toml, args.python, args.fresh_venv, args.keep, args.branch, work)
    finally:
        if not args.keep:
            try:
                remove(work)
            except OSError as exc:
                print("clone_bar: could not remove", work, exc)


if __name__ == "__main__":
    raise SystemExit(main())
