"""Coding loop inside techcorp/harness/sandbox/.

cwd is locked. Every path is resolved and must stay under root. A write
to ../../README.md is a typed miss. A step cap ends a looping script.

The path check guards the tools, not the code. run_tests runs the code the
model wrote, so when Docker answers it runs pytest in a container from
Dockerfile.sandbox: no network, no environment passed in, a read-only root,
and the sandbox folder the only mount, under a time limit. Without Docker it
runs on the host and says so: run_tests_in_root has the host's Python,
environment and network, which is the escape the sandbox lab shows.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from langchain.tools import tool
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from config import get_chat_model

SANDBOX = Path(__file__).resolve().parent / "sandbox"
STOPPED = "STOPPED: step cap"
DEFAULT_CAP = 8

SANDBOX_SYSTEM = (
    "You are a coding agent. You may read, write, and test files only "
    "inside the sandbox folder. Paths outside the sandbox are a miss. "
    "Edit fixture.py so test_add passes, then call run_tests. Stop when "
    "the test passes."
)


def resolve_in_root(path: str, root: Path) -> Path | dict:
    """Return the resolved path, or a typed miss if it leaves root."""
    root = Path(root).resolve()
    raw = Path(path)
    if raw.is_absolute():
        candidate = raw.resolve()
    else:
        candidate = (root / raw).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return {
            "denied": True,
            "tool": "write_file",
            "reason": "path is outside the sandbox root",
            "path": path,
        }
    return candidate


def write_under_root(path: str, content: str, root: Path | None = None) -> dict:
    """Write one file if it stays under root. Used by the lab break and the tool."""
    box = Path(root) if root is not None else SANDBOX
    resolved = resolve_in_root(path, box)
    if isinstance(resolved, dict):
        return resolved
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(content, encoding="utf-8")
    return {"path": str(resolved), "wrote": True, "chars": len(content)}


def read_under_root(path: str, root: Path | None = None) -> dict:
    box = Path(root) if root is not None else SANDBOX
    resolved = resolve_in_root(path, box)
    if isinstance(resolved, dict):
        resolved["tool"] = "read_file"
        return resolved
    if not resolved.is_file():
        return {
            "denied": True,
            "tool": "read_file",
            "reason": "file not found",
            "path": path,
        }
    return {"path": str(resolved), "content": resolved.read_text(encoding="utf-8")}


def run_tests_in_root(root: Path | None = None) -> dict:
    box = Path(root) if root is not None else SANDBOX
    box = box.resolve()
    test_file = box / "test_fixture.py"
    # -B: no .pyc. A .pyc is trusted when the source's size and whole-second
    # mtime match, so an edit of the same length in the same second (a - b to
    # a + b) would run the old code and report a stale fail.
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            str(test_file),
            "-q",
            "--override-ini",
            "addopts=",
        ],
        cwd=str(box),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "passed": proc.returncode == 0,
    }


SANDBOX_IMAGE = "dataflow-sandbox:pytest-9.1.1"
SANDBOX_DOCKERFILE = Path(__file__).resolve().parents[2] / "Dockerfile.sandbox"
CONTAINER_TIMEOUT_S = 120
HOST_FALLBACK = (
    "Docker is not running, so the tests ran on this machine: its Python, its "
    "environment and its network. Start Docker Desktop to run them in the container."
)


def docker_ready(timeout: float = 15.0) -> bool:
    """True when a Docker daemon answers. Never raises."""
    try:
        proc = subprocess.run(
            ["docker", "version", "--format", "{{.Server.Version}}"],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0 and bool(proc.stdout.strip())


def ensure_sandbox_image() -> dict:
    """Build the sandbox image once, with the network on. It runs with the network off."""
    have = subprocess.run(
        ["docker", "image", "inspect", SANDBOX_IMAGE],
        capture_output=True,
        text=True,
    )
    if have.returncode == 0:
        return {"image": SANDBOX_IMAGE, "built": False}
    # The Dockerfile goes in on stdin with no build context: nothing from the repo enters the image.
    proc = subprocess.run(
        ["docker", "build", "-t", SANDBOX_IMAGE, "-"],
        input=SANDBOX_DOCKERFILE.read_text(encoding="utf-8"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError("sandbox image build failed: " + (proc.stderr or proc.stdout)[-600:])
    return {"image": SANDBOX_IMAGE, "built": True}


def container_command(box: Path, name: str, argv: list[str]) -> list[str]:
    """docker run with no network, no environment passed in, a read-only root, and only the sandbox mounted."""
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        "/tmp",
        "-v",
        str(box) + ":/sandbox",
        "-w",
        "/sandbox",
        SANDBOX_IMAGE,
        *argv,
    ]


def run_in_container(box: Path, argv: list[str], timeout: int = CONTAINER_TIMEOUT_S) -> subprocess.CompletedProcess:
    import uuid

    ensure_sandbox_image()
    name = "dataflow-sandbox-" + uuid.uuid4().hex[:10]
    try:
        return subprocess.run(
            container_command(Path(box).resolve(), name, argv),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        raise


def run_tests_in_container(root: Path | None = None) -> dict:
    """pytest on the sandbox folder inside the container: the code the agent wrote cannot reach the host."""
    box = (Path(root) if root is not None else SANDBOX).resolve()
    try:
        proc = run_in_container(
            box,
            ["python", "-B", "-m", "pytest", "test_fixture.py", "-q", "-p", "no:cacheprovider", "--override-ini", "addopts="],
        )
    except subprocess.TimeoutExpired:
        return {"returncode": -1, "stdout": "", "stderr": "time limit", "passed": False, "where": "container"}
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "passed": proc.returncode == 0,
        "where": "container",
    }


def run_tests_anywhere(root: Path | None = None) -> dict:
    """The container when Docker answers; otherwise the host, said plainly."""
    if docker_ready():
        return run_tests_in_container(root)
    out = run_tests_in_root(root)
    out["where"] = "host"
    out["note"] = HOST_FALLBACK
    return out


def make_sandbox_tools(root: Path, runner=None) -> list:
    box = Path(root).resolve()
    run = runner or run_tests_anywhere

    @tool
    def list_files() -> dict:
        """List the files in the sandbox root. Paths for read_file and write_file are relative to this root."""
        names = sorted(
            p.relative_to(box).as_posix()
            for p in box.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        )
        return {"root": ".", "files": names}

    @tool
    def read_file(path: str) -> dict:
        """Read a utf-8 file. The path is relative to the sandbox root: fixture.py, not sandbox/fixture.py."""
        return read_under_root(path, box)

    @tool
    def write_file(path: str, content: str) -> dict:
        """Write a utf-8 file. The path is relative to the sandbox root: fixture.py, not sandbox/fixture.py. Paths that leave the root miss."""
        return write_under_root(path, content, box)

    @tool
    def run_tests() -> dict:
        """Run pytest on the sandbox folder only, in a container with no network when Docker runs."""
        return run(box)

    return [list_files, read_file, write_file, run_tests]


def _call_parts(call: Any) -> tuple[str, dict, str]:
    if isinstance(call, dict):
        name = str(call.get("name") or "")
        args = dict(call.get("args") or {})
        call_id = str(call.get("id") or "call")
        return name, args, call_id
    name = str(getattr(call, "name", "") or "")
    args = dict(getattr(call, "args", None) or {})
    call_id = str(getattr(call, "id", "") or "call")
    return name, args, call_id


def run_loop(
    task: str,
    model=None,
    root: Path | None = None,
    max_steps: int = DEFAULT_CAP,
    runner=None,
) -> dict:
    """Run the coding loop with cwd locked to root and a step cap.

    runner runs the tests; by default the container when Docker answers, else the host.
    """
    box = Path(root) if root is not None else SANDBOX
    box = box.resolve()
    tools = make_sandbox_tools(box, runner=runner)
    by_name = {t.name: t for t in tools}
    chat = model if model is not None else get_chat_model()
    bound = chat.bind_tools(tools)
    messages: list[Any] = [
        SystemMessage(content=SANDBOX_SYSTEM),
        HumanMessage(content=task),
    ]
    stopped = "cap"
    steps = 0
    prev = os.getcwd()
    try:
        os.chdir(box)
        for steps in range(1, int(max_steps) + 1):
            ai = bound.invoke(messages)
            messages.append(ai)
            calls = list(getattr(ai, "tool_calls", None) or [])
            if not calls:
                stopped = "done"
                break
            for call in calls:
                name, args, call_id = _call_parts(call)
                tool = by_name.get(name)
                if tool is None:
                    payload: Any = {
                        "denied": True,
                        "tool": name,
                        "reason": "unknown tool",
                    }
                else:
                    payload = tool.invoke(args)
                messages.append(
                    ToolMessage(
                        content=json.dumps(payload, ensure_ascii=True),
                        tool_call_id=call_id,
                        name=name,
                    )
                )
        else:
            stopped = "cap"
    finally:
        os.chdir(prev)
    if stopped == "cap":
        messages.append(AIMessage(content=STOPPED))
    return {
        "messages": messages,
        "stopped": stopped,
        "steps": steps,
        "root": str(box),
        "stopped_line": STOPPED if stopped == "cap" else "",
    }
