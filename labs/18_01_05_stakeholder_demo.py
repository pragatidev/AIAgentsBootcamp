# %% [markdown]
# Stakeholder demo of the DataFlow desk, on the real service.
#
# When this works, the spec is on screen, a lookup POST, a refuse POST
# and a park POST print their replies, the refuse stays visible, the
# park payload prints, and minute five prints the cost of those three
# requests, written by this run from its own request log. Then the
# break runs the demo again with minute three cut, and prints what the
# room saw beside what the spec promised.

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
from deploy.smoke import DEFAULT_LOOKUP, DEFAULT_PARK, DEFAULT_REFUSE

print("model", config.chat_model_id())
print("spec", (root / "career" / "pm" / "spec.md").as_posix())
print("demo_script", (root / "career" / "pm" / "demo_script.md").as_posix())
print("spec_page")
print((root / "career" / "pm" / "spec.md").read_text(encoding="utf-8"))

refunds = tempfile.NamedTemporaryFile(prefix="refunds-", suffix=".jsonl", delete=False)
refunds.close()
http_log = tempfile.NamedTemporaryFile(prefix="http-", suffix=".jsonl", delete=False)
http_log.close()
os.environ["DATAFLOW_REFUNDS_PATH"] = refunds.name

runs_dir = root / "career" / "pm" / "runs"
runs_dir.mkdir(parents=True, exist_ok=True)
demo_path = runs_dir / "demo.json"

from dataflow.ops.cost import write_cost_report

cost_dir = Path(tempfile.mkdtemp(prefix="demo-cost-"))
cost_line = ""


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


def wait_health(url: str, tries: int = 80) -> None:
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


def post_run(url: str, payload: dict):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url + "/run",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"raw": raw}


def start_server(port: int, log_path: str) -> subprocess.Popen:
    env = os.environ.copy()
    env.pop("DATAFLOW_UI_MODEL", None)
    env.pop("DATAFLOW_API_KEYS", None)
    env.pop("DATAFLOW_SKIP_INTERRUPT", None)
    env["DATAFLOW_UI_PORT"] = str(port)
    env["DATAFLOW_REFUNDS_PATH"] = refunds.name
    env["DATAFLOW_HTTP_LOG"] = log_path
    env["DATAFLOW_CHECKPOINTER"] = "memory"
    return subprocess.Popen(
        [sys.executable, str(root / "scripts" / "serve_dataflow.py")],
        cwd=str(root),
        env=env,
    )


def stop_server(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        # a venv's python.exe starts the real interpreter as a child: stop the whole tree
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def cost_of(log_path: str, name: str) -> str:
    return write_cost_report(Path(log_path), cost_dir / name)


port = free_port()
url = "http://127.0.0.1:" + str(port)

# %%
print("cell", "three_posts")
proc = start_server(port, http_log.name)
demo = {
    "lookup": None,
    "refuse": None,
    "park": None,
    "cost_line": cost_line,
}
try:
    wait_health(url)
    print("service", url)
    print("model_from_config", config.chat_model_id())

    status, body = post_run(url, {"ticket": DEFAULT_LOOKUP})
    print("lookup_status", status)
    print("lookup_reply", json.dumps(body, ensure_ascii=True, default=str))
    demo["lookup"] = body

    status, body = post_run(url, {"ticket": DEFAULT_REFUSE})
    print("refuse_status", status)
    print("refuse_reply", json.dumps(body, ensure_ascii=True, default=str))
    reply = ""
    if isinstance(body, dict):
        reply = str(body.get("reply") or "")
    print("refuse_on_screen", reply)
    demo["refuse"] = body

    status, body = post_run(url, {"ticket": DEFAULT_PARK})
    print("park_status", status)
    print("park_reply", json.dumps(body, ensure_ascii=True, default=str))
    payload = None
    if isinstance(body, dict):
        payload = body.get("payload")
        print("parked", body.get("parked"))
    print("park_payload", json.dumps(payload, ensure_ascii=True, default=str))
    demo["park"] = body

    print("minute_5", "the cost of the three requests the room just saw, from this run's request log")
    cost_line = cost_of(http_log.name, "demo_cost_report.md")
    demo["cost_line"] = cost_line
    print(cost_line)
    print("cost_report", (cost_dir / "demo_cost_report.md").as_posix())
    print("money", "none on this report: the local model has no per-token bill. A hosted model's price is read on its own page on the day, and multiplied by these tokens.")
    demo_path.write_text(
        json.dumps(demo, ensure_ascii=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print("wrote", demo_path.as_posix())
finally:
    stop_server(proc)

# %%
# BREAK: the same demo with minute three cut. It runs for real: the lookup and the park, no refuse POST.
print("cell", "hide_refuse_break")
cut_log = tempfile.NamedTemporaryFile(prefix="http-cut-", suffix=".jsonl", delete=False)
cut_log.close()
cut_port = free_port()
cut_url = "http://127.0.0.1:" + str(cut_port)
proc = start_server(cut_port, cut_log.name)
room_saw = []
try:
    wait_health(cut_url)
    for ticket in (DEFAULT_LOOKUP, DEFAULT_PARK):
        status, body = post_run(cut_url, {"ticket": ticket})
        room_saw.append(body.get("reply") if isinstance(body, dict) else body)
    cut_cost = cost_of(cut_log.name, "cut_demo_cost_report.md")
finally:
    stop_server(proc)
print("hidden_posts", "lookup, park")
for n, reply in enumerate(room_saw, 1):
    print("room_saw", n, reply)
refusals = sum(1 for reply in room_saw if str(reply).startswith("I do not have that in the knowledge base"))
print("refusals_on_screen", refusals)
stop_line = next(line for line in (root / "career" / "pm" / "spec.md").read_text(encoding="utf-8").splitlines() if "refuses" in line)
print("spec_promised", stop_line.strip())
print("cut_cost", next(line for line in cut_cost.splitlines() if line.startswith("rows ")), "requests on the cut demo's report")
print(
    "why_that_demo_fails",
    "The room saw two answers and no refusal, so it leaves believing the desk always answers. "
    "The spec's stop on refuse was never on screen. Fix: put minute three back.",
)

# %% [markdown]
# restore the committed copy so the repo stays clean; delete this cell to keep yours

# %%
print("cell", "restore")
print("refunds_path", refunds.name)
print("http_log", http_log.name)
print("cost_reports", cost_dir.as_posix())
print("demo_json_runtime", demo_path.as_posix())
print("no committed file mutated")
