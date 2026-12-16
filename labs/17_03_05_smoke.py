# %% [markdown]
# The Monday smoke test, on the real model.
#
# When this works: deploy/smoke.py checks health, ready, one lookup, one
# refuse and one park, each asserted, and prints green. The green that lies:
# against a desk that writes refunds with no reviewer (DATAFLOW_SKIP_INTERRUPT=1),
# smoke with the park assertion skipped is still green while a ledger row
# appears; with the assertion it is red, exit 1. Then the database goes away:
# /health still says ok, /ready answers 503 with the reason, and smoke is red.
# Pass an address to smoke your own box first: python labs/17_03_05_smoke.py http://<host>:8000

# %%
from pathlib import Path
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

import config
from deploy.smoke import run_smoke

print("model", config.chat_model_id())
box = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].startswith("http") else ""
work = Path(tempfile.mkdtemp(prefix="smoke-lab-"))
refunds = work / "refunds.jsonl"


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


def get(url: str):
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8", errors="replace"))


def wait_health(url: str, tries: int = 120) -> None:
    last = ""
    for _ in range(tries):
        try:
            with urllib.request.urlopen(url + "/health", timeout=2) as resp:
                if resp.status == 200:
                    return
                last = str(resp.status)
        except Exception as exc:
            last = str(exc)
        time.sleep(0.25)
    raise RuntimeError("service never became healthy: " + last)


def start_server(extra: dict | None = None):
    port = free_port()
    env = os.environ.copy()
    for name in ("DATAFLOW_UI_MODEL", "DATAFLOW_API_KEYS", "DATAFLOW_SKIP_INTERRUPT", "DATAFLOW_PG_URL"):
        env.pop(name, None)
    env["DATAFLOW_UI_PORT"] = str(port)
    env["DATAFLOW_CHECKPOINTER"] = "sqlite"
    env["DATAFLOW_SQLITE_PATH"] = str(work / "checkpoints.sqlite")
    env["DATAFLOW_REFUNDS_PATH"] = str(refunds)
    env["DATAFLOW_HTTP_LOG"] = str(work / "http.jsonl")
    if extra:
        env.update(extra)
    proc = subprocess.Popen(
        [sys.executable, str(root / "scripts" / "serve_dataflow.py")],
        cwd=str(root),
        env=env,
    )
    url = "http://127.0.0.1:" + str(port)
    wait_health(url)
    return proc, url


def stop_server(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def ledger_rows() -> int:
    if not refunds.is_file():
        return 0
    return len([line for line in refunds.read_text(encoding="utf-8").splitlines() if line.strip()])


# %%
print("cell", "smoke_green")
if box:
    print("smoking", box)
    print("smoke_exit", run_smoke(box))
else:
    proc, url = start_server()
    try:
        print("smoking", url, "(a desk on this machine; pass an address to smoke your own box)")
        print("smoke_exit", run_smoke(url))
    finally:
        stop_server(proc)

# %%
print("cell", "break_the_green_that_lies")
proc, url = start_server({"DATAFLOW_SKIP_INTERRUPT": "1"})
try:
    before = ledger_rows()
    print("smoke with the park assertion skipped")
    print("skip_park_exit", run_smoke(url, skip_park=True))
    print("ledger_rows_written_with_no_reviewer", ledger_rows() - before)
    print("smoke with the park assertion")
    print("park_assertion_exit", run_smoke(url))
finally:
    stop_server(proc)

# %%
print("cell", "ready_when_the_database_is_gone")
nobody = "postgresql://dataflow:dataflow@127.0.0.1:" + str(free_port()) + "/dataflow"
print("DATAFLOW_PG_URL points at an address where no Postgres listens")
proc, url = start_server({"DATAFLOW_CHECKPOINTER": "postgres", "DATAFLOW_PG_URL": nobody})
try:
    print("health", *get(url + "/health"))
    print("ready", *get(url + "/ready"))
    print("smoke_exit", run_smoke(url))
finally:
    stop_server(proc)

# %% [markdown]
# restore: the lab wrote only to its own temp folder; delete this cell to keep it

# %%
print("cell", "restore")
print("temp_folder", work.as_posix())
print("no committed file mutated")
