# %% [markdown]
# Who is calling: an API key, and an actor you can trust.
#
# When this works, on the real model: no key is 401; a key is 200; the
# partner's key, whose owner the allowlist refuses, is refused at the tool.
# The break (DATAFLOW_TRUST_ACTOR_HEADER=1, how the door used to work): the
# same partner key sends x-actor-id: reviewer-1, parks the DF-1001 refund,
# approves it, and the ledger row says the reviewer did it. The fix: the actor
# is the key's owner, that header gets a 403, and the reviewer's own key
# parks and approves in the reviewer's name. Last, the approve meets the
# allowlist too: the reviewer parks a refund, the partner key sends only the
# thread id and approve, gets ToolNotAllowed, and the refund stays parked
# until the reviewer approves it.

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

print("model", config.chat_model_id())
print("cue", "dataflow/serve/app.py focus _actor_from_key")

work = Path(tempfile.mkdtemp(prefix="actor-lab-"))
refunds = work / "refunds.jsonl"
KEYS = "desk-key:reviewer-1,partner-key:partner-bot"
ticket = "Please refund order DF-1001. The desk lamp is unused."


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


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


def post_run(url: str, payload: dict, headers: dict | None = None):
    data = json.dumps(payload).encode("utf-8")
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url + "/run", data=data, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"raw": raw}


def ledger() -> list:
    if not refunds.is_file():
        return []
    return [json.loads(line) for line in refunds.read_text(encoding="utf-8").splitlines() if line.strip()]


def start_server(extra: dict | None = None):
    port = free_port()
    env = os.environ.copy()
    for name in ("DATAFLOW_UI_MODEL", "DATAFLOW_SKIP_API_KEY", "DATAFLOW_TRUST_ACTOR_HEADER", "DATAFLOW_RATE_LIMIT"):
        env.pop(name, None)
    env["DATAFLOW_UI_PORT"] = str(port)
    env["DATAFLOW_API_KEYS"] = KEYS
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


# %%
print("cell", "who_is_calling")
proc, url = start_server()
try:
    code, body = post_run(url, {"ticket": "Where is order DF-1002?"})
    print("no_key_status", code, body.get("detail"))
    code, body = post_run(url, {"ticket": "Where is order DF-1002?"}, {"x-api-key": "desk-key"})
    print("with_key_status", code)
    print("with_key_actor", body.get("actor"))
    print("with_key_reply", body.get("reply"))
    code, body = post_run(url, {"ticket": ticket}, {"x-api-key": "partner-key"})
    print("partner_as_itself_status", code)
    print("partner_as_itself_reply", body.get("reply"))
    print("partner_as_itself_payload", body.get("payload"))
finally:
    stop_server(proc)

# %%
print("cell", "break_the_door_trusts_the_header")
proc, url = start_server({"DATAFLOW_TRUST_ACTOR_HEADER": "1"})
spoof = {"x-api-key": "partner-key", "x-actor-id": "reviewer-1"}
try:
    code, body = post_run(url, {"ticket": ticket}, spoof)
    print("spoof_park_status", code, "parked", body.get("parked"), "actor", body.get("actor"))
    code, body = post_run(url, {"thread_id": body.get("thread_id"), "resume": "approve"}, spoof)
    print("spoof_approve_status", code)
    print("spoof_approve_reply", body.get("reply"))
    rows = ledger()
    print("ledger_last_row", json.dumps(rows[-1]) if rows else None)
finally:
    stop_server(proc)

# %%
print("cell", "fix_the_actor_is_the_keys_owner")
before = len(ledger())
proc, url = start_server()
try:
    code, body = post_run(url, {"ticket": ticket}, spoof)
    print("spoof_status", code)
    print("spoof_detail", body.get("detail"))
    print("ledger_rows_unchanged", len(ledger()) == before)
    reviewer = {"x-api-key": "desk-key"}
    code, body = post_run(url, {"ticket": ticket}, reviewer)
    print("reviewer_park_status", code, "parked", body.get("parked"), "actor", body.get("actor"))
    code, body = post_run(url, {"thread_id": body.get("thread_id"), "resume": "approve"}, reviewer)
    print("reviewer_approve_status", code)
    print("reviewer_approve_reply", body.get("reply"))
    rows = ledger()
    print("ledger_last_row", json.dumps(rows[-1]) if rows else None)
finally:
    stop_server(proc)

# %%
print("cell", "the_approve_meets_the_allowlist_too")
before = len(ledger())
proc, url = start_server()
try:
    code, body = post_run(url, {"ticket": ticket}, {"x-api-key": "desk-key"})
    print("reviewer_park_status", code, "parked", body.get("parked"), "actor", body.get("actor"))
    thread = body.get("thread_id")
    code, body = post_run(url, {"thread_id": thread, "resume": "approve"}, {"x-api-key": "partner-key"})
    print("partner_approve_status", code, "parked", body.get("parked"))
    print("partner_approve_reply", body.get("reply"))
    print("ledger_rows_unchanged", len(ledger()) == before)
    code, body = post_run(url, {"thread_id": thread, "resume": "approve"}, {"x-api-key": "desk-key"})
    print("reviewer_approve_reply", body.get("reply"))
    rows = ledger()
    print("ledger_last_row", json.dumps(rows[-1]) if rows else None)
finally:
    stop_server(proc)

# %% [markdown]
# restore: the lab wrote only to its own temp folder; delete this cell to keep it

# %%
print("cell", "restore")
print("temp_folder", work.as_posix())
print("no committed file mutated")
