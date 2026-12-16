# %% [markdown]
# Wire PostgresSaver and resume a parked DataFlow refund.
#
# When this works: the door runs on Postgres, a refund parks, the server is
# killed, a new server starts, and the reviewer's approve by thread id alone
# issues the refund: one ledger row. The break restarts the door with
# DATAFLOW_FORGET_THREADS=1, the door's old habit of keeping its thread map
# in memory: the approve comes back 200 with an empty reply and no refund,
# while the park is still in Postgres. Last, a resume without the thread id
# starts a new conversation. Start Postgres first: docker compose up -d postgres.
# If Postgres does not answer, the lab says so and runs on SQLite instead,
# where the break cell says why it does not apply and sends no approve.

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
print("cue", "dataflow/serve/app.py focus PostgresSaver")

work = Path(tempfile.mkdtemp(prefix="pg-resume-"))
refunds = work / "refunds.jsonl"
http_log = work / "http.jsonl"
sqlite_path = work / "serve_checkpoints.sqlite"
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


def post_json(url: str, payload: dict):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}
    )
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
    env.pop("DATAFLOW_UI_MODEL", None)
    env.pop("DATAFLOW_API_KEYS", None)
    env.pop("DATAFLOW_FORGET_THREADS", None)
    env["DATAFLOW_UI_PORT"] = str(port)
    if use_postgres:
        env["DATAFLOW_CHECKPOINTER"] = "postgres"
        env["DATAFLOW_PG_URL"] = pg_url
    else:
        env["DATAFLOW_CHECKPOINTER"] = "sqlite"
        env["DATAFLOW_SQLITE_PATH"] = str(sqlite_path)
    env["DATAFLOW_REFUNDS_PATH"] = str(refunds)
    env["DATAFLOW_HTTP_LOG"] = str(http_log)
    if extra:
        env.update(extra)
    proc = subprocess.Popen(
        [sys.executable, str(root / "scripts" / "serve_dataflow.py")],
        cwd=str(root),
        env=env,
    )
    url = "http://127.0.0.1:" + str(port)
    wait_health(url)
    print("server_up", url, "pid", proc.pid, "checkpointer", env["DATAFLOW_CHECKPOINTER"])
    return proc, url


def kill_server(proc: subprocess.Popen) -> None:
    print("killing_process", proc.pid)
    proc.kill()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    time.sleep(0.5)


# %%
print("cell", "postgres_import_and_reach")
from langgraph.checkpoint.postgres import PostgresSaver

print("imported_PostgresSaver", PostgresSaver.__name__)
pg_url = os.environ.get(
    "DATAFLOW_PG_URL",
    "postgresql://dataflow:dataflow@localhost:5432/dataflow",
)
print("trying_postgres", pg_url)
try:
    import psycopg

    conn = psycopg.connect(pg_url, connect_timeout=5)
    conn.close()
    use_postgres = True
    print("postgres_reachable", True)
except Exception as exc:
    use_postgres = False
    print("postgres_reachable", False)
    print("postgres_error", type(exc).__name__ + ":", exc)
    print("Postgres is not up, so this run uses SQLite, a file on this machine. To run it on Postgres: start Docker Desktop,")
    print("run docker compose up -d postgres, wait a few seconds, and run this lab again.")

# %%
print("cell", "park_then_kill")
proc, url = start_server()
try:
    code, parked = post_json(url + "/run", {"ticket": ticket})
    print("park_status", code)
    print("parked", parked.get("parked"))
    print("park_thread", parked.get("thread_id"))
    print("park_question", (parked.get("payload") or {}).get("question"))
    tid = parked.get("thread_id")
finally:
    kill_server(proc)
print("ledger_rows_after_park", len(ledger()))

# %%
print("cell", "break_the_door_forgets_the_thread")
if not use_postgres:
    print("skipped on SQLite: the door keeps its thread map in a file beside the database, so a restarted door")
    print("still finds the thread. The break shows on Postgres, where that map lived only in memory. No approve sent.")
else:
    proc, url = start_server({"DATAFLOW_FORGET_THREADS": "1"})
    try:
        code, body = post_json(url + "/run", {"thread_id": tid, "resume": "approve"})
        print("forgetful_approve_status", code)
        print("forgetful_approve_parked", body.get("parked"))
        print("forgetful_approve_route", body.get("route"))
        print("forgetful_approve_reply", repr(body.get("reply")))
        print("forgetful_ledger_rows", len(ledger()))
    finally:
        kill_server(proc)

# %%
print("cell", "fix_the_door_asks_the_saver")
proc, url = start_server()
try:
    code, same = post_json(url + "/run", {"thread_id": tid})
    print("with_thread_status", code)
    print("with_thread_parked", same.get("parked"))
    print("with_thread_question", (same.get("payload") or {}).get("question"))
    code, done = post_json(url + "/run", {"thread_id": tid, "resume": "approve"})
    print("approve_status", code)
    print("approve_reply", done.get("reply"))
    rows = ledger()
    print("ledger_rows", len(rows))
    for row in rows:
        print("ledger_row", json.dumps(row))

    print("cell", "resume_without_the_thread_id")
    code, fresh = post_json(url + "/run", {"ticket": ticket})
    print("without_thread_status", code)
    print("without_thread_id", fresh.get("thread_id"))
    print("without_thread_starts_over", fresh.get("thread_id") != tid)
finally:
    kill_server(proc)

# %%
print("cell", "count_the_thread_in_postgres")
if use_postgres:
    with psycopg.connect(pg_url) as conn:
        for table in ("checkpoints", "checkpoint_writes", "checkpoint_blobs"):
            count = conn.execute(
                "select count(*) from " + table + " where thread_id = %s", (tid,)
            ).fetchone()[0]
            print("rows_for_thread", table, count)
        names = conn.execute(
            "select table_name from information_schema.tables"
            " where table_schema = 'public' and table_name like 'checkpoint%' order by 1"
        ).fetchall()
        print("setup_made", [n[0] for n in names])
else:
    print("skipped: this run used SQLite")

# %% [markdown]
# restore: the lab wrote only to its own temp folder; delete this cell to keep it

# %%
print("cell", "restore")
print("temp_folder", work.as_posix())
print("repo files untouched")
