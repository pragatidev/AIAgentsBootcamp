# %% [markdown]
# Test the DataFlow agent UI with Playwright.
#
# When this works, one plain question warms the desk before anything is
# timed, the early innerText read is printed five times, two Playwright
# tests go green, and a screenshot of the policy answer sits at
# eval/ui/screens/runs/policy_citation.png, a folder git ignores.
#
# Run this one from the terminal: `python labs/10_03_04_playwright_ui.py`.
# no-twin: the Playwright sync API refuses to start inside a Jupyter kernel, which already runs an event loop.

# %%
from pathlib import Path
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

import config
from eval.ui.test_dataflow_chat import read_answer_early

print("model", config.chat_model_id())


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


def wait_health(url: str, tries: int = 60) -> None:
    for _ in range(tries):
        try:
            with urllib.request.urlopen(url + "/health", timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError("ui never became healthy at " + url)


def stop_server(proc: subprocess.Popen) -> None:
    """Stop the server whatever happened above, so no run leaves one on a port."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        # On Windows a venv's python.exe starts the real interpreter as a child: stop the whole tree.
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def ask_once(url: str, question: str) -> str:
    """POST one question to /chat and read the whole stream."""
    request = urllib.request.Request(
        url + "/chat",
        data=json.dumps({"question": question}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=600) as resp:
        return resp.read().decode("utf-8", errors="replace")


port = free_port()
env = os.environ.copy()
env.pop("DATAFLOW_UI_MODEL", None)
env["DATAFLOW_UI_PORT"] = str(port)
proc = subprocess.Popen(
    [sys.executable, str(root / "scripts" / "serve_dataflow.py")],
    cwd=str(root),
    env=env,
)
url = "http://127.0.0.1:" + str(port)
print("url", url)

# %%
print("cell", "early_innertext")
from playwright.sync_api import sync_playwright

screen_dir = root / "eval" / "ui" / "screens" / "runs"
screen_dir.mkdir(parents=True, exist_ok=True)
screen_path = screen_dir / "policy_citation.png"
early_reads = []
try:
    wait_health(url)
    # The server builds the "all" index on its first question. On a fresh clone that takes
    # longer than any timed wait below, so the index is built here and one plain question
    # goes to the server first. Neither is timed.
    print("warm", "the all index and one plain question first, so the timed waits below never include building the index")
    from dataflow.tools.retrieve import get_index

    embeddings = config.get_embeddings()
    try:
        get_index(embeddings, scope="all")
    except Exception as exc:
        why = " ".join(str(exc).split())[:200]
        refused = "refused" in why.lower() or "connect" in why.lower()
        print("embedder_refused" if refused else "index_build_failed", getattr(embeddings, "model", ""), type(exc).__name__, why)
        raise SystemExit(1)
    t0 = time.perf_counter()
    try:
        body = ask_once(url, "What is the customer return window?")
    except Exception as exc:
        print("warm_failed", type(exc).__name__, " ".join(str(exc).split())[:200], "(the server's log above says why)")
        raise SystemExit(1)
    if '"done": true' not in body:
        print("warm_failed", "the stream ended before its done event (the server's log above says why)")
        raise SystemExit(1)
    print("warm_seconds", round(time.perf_counter() - t0, 1))
    with sync_playwright() as player:
        browser = player.chromium.launch(headless=True)
        page = browser.new_page()
        for i in range(5):
            page.goto(url)
            page.fill("#q", "What is the customer return window?")
            page.click("#send")
            seen = read_answer_early(page)
            early_reads.append(seen)
            print("early_read", i + 1, repr(seen[:200]))
            page.locator(".citation").wait_for(timeout=120_000)
            if i == 0:
                page.screenshot(path=str(screen_path), full_page=True)
                print("screenshot", screen_path.as_posix())
        browser.close()
finally:
    stop_server(proc)
    print("server_stopped", proc.poll() is not None)

complete = [row for row in early_reads if "30 days" in row or "return" in row.lower()]
if len(complete) == len(early_reads):
    print("early_read_complete_every_time", True)
    print("the early read happened to be complete every time; not faked")
else:
    print("early_read_complete_every_time", False)
    print("early_read_partial_count", len(early_reads) - len(complete))

# %%
print("cell", "two_tests_green")
result = subprocess.run(
    [
        sys.executable,
        "-m",
        "pytest",
        "eval/ui/test_dataflow_chat.py::test_policy_question_shows_citation",
        "eval/ui/test_dataflow_chat.py::test_unknown_question_refuses",
        "-q",
        "--override-ini",
        "addopts=",
    ],
    cwd=str(root),
    capture_output=True,
    text=True,
    encoding="utf-8",
)
print(result.stdout)
print(result.stderr)
print("pytest_exit", result.returncode)
