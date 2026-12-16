# %% [markdown]
# Dockerfile and Compose for the DataFlow desk.
#
# When this works: the broken image (Dockerfile.broken, WORKDIR /wrong) builds
# with no error, then its container exits with code 1, its log ends in
# ModuleNotFoundError, and health never answers. The fixed image then runs
# beside Postgres in compose: health ok, one lookup, a refund parked, the
# container restarted, and the refund approved by thread id from a container
# that did not exist when it parked. deploy/runs/docker_request.json is
# written from the real container. Docker Desktop must be running, and
# Ollama on this machine (the container reaches it at host.docker.internal).

# %%
from pathlib import Path
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

from labs._quiet_exit import quiet_exit

BASE = "http://127.0.0.1:8000"
TICKET_LOOKUP = "Where is order DF-1002?"
TICKET_REFUND = "Please refund order DF-1001. The desk lamp is unused."


def docker(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", *args],
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def compose(*args: str) -> subprocess.CompletedProcess:
    return docker("compose", "--profile", "ship", *args)


def last_line(done: subprocess.CompletedProcess) -> str:
    said = (done.stderr or done.stdout or "").strip().splitlines()
    return said[-1] if said else ""


def get(url: str, timeout: float = 3):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")
    except Exception as exc:
        return 0, type(exc).__name__ + ": " + str(exc)


def post(payload: dict):
    req = urllib.request.Request(
        BASE + "/run",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, {"raw": exc.read().decode("utf-8", errors="replace")}


def wait_health(seconds: int = 180) -> bool:
    print("waiting for health ", end="", flush=True)
    end = time.time() + seconds
    while time.time() < end:
        code, body = get(BASE + "/health")
        if code == 200:
            print(" ok")
            return True
        print(".", end="", flush=True)
        time.sleep(2)
    print(" no answer")
    return False


def docker_health(service: str = "dataflow", seconds: int = 90) -> str:
    cid = compose("ps", "-q", service).stdout.strip()
    status = ""
    end = time.time() + seconds
    while cid and time.time() < end:
        status = docker("inspect", "--format", "{{.State.Health.Status}}", cid).stdout.strip()
        if status != "starting":
            break
        time.sleep(3)
    return status


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


# %%
print("cell", "docker_is_running")
try:
    info = docker("info", "--format", "{{.ServerVersion}}")
except FileNotFoundError:
    info = None
if info is None or info.returncode != 0:
    quiet_exit("Docker is not running: start Docker Desktop, then run this lab again.")
else:
    print("docker_server", info.stdout.strip())

# %%
print("cell", "the_two_dockerfiles")
good = (root / "Dockerfile").read_text(encoding="utf-8").splitlines()
bad = (root / "Dockerfile.broken").read_text(encoding="utf-8").splitlines()
print("--- Dockerfile ---")
for n, line in enumerate(good, 1):
    print(str(n).rjust(2), line)
print("--- end ---")
for n, (a, b) in enumerate(zip(good, bad), 1):
    if a != b:
        print("Dockerfile.broken line", n, "differs:", b, "  (the Dockerfile says:", a + ")")

# %%
print("cell", "break_build_and_run_the_broken_image")
t0 = time.time()
built = docker("build", "-f", "Dockerfile.broken", "-t", "dataflow-desk:broken", ".")
print("broken_build_exit", built.returncode, "seconds", round(time.time() - t0))
if built.returncode != 0:
    print("docker_said", last_line(built))
else:
    docker("rm", "-f", "dataflow-broken")
    port = free_port()
    run = docker("run", "-d", "--name", "dataflow-broken", "-p", str(port) + ":8000", "dataflow-desk:broken")
    print("broken_run_exit", run.returncode)
    state = ""
    for _ in range(30):
        state = docker("inspect", "--format", "{{.State.Status}} {{.State.ExitCode}}", "dataflow-broken").stdout.strip()
        if state.startswith("exited"):
            break
        time.sleep(1)
    print("broken_container", state)
    code, body = get("http://127.0.0.1:" + str(port) + "/health")
    print("broken_health", code if code else "no answer", "" if code else body)
    print("docker ps -a:", docker("ps", "-a", "--filter", "name=dataflow-broken", "--format", "{{.Names}} {{.Status}}").stdout.strip())
    logs = docker("logs", "dataflow-broken")
    tail = (logs.stdout + logs.stderr).strip().splitlines()
    print("docker logs, last line:", tail[-1] if tail else "")
    docker("rm", "-f", "dataflow-broken")

# %%
print("cell", "fix_build_and_start_the_stack")
t0 = time.time()
built = compose("build", "dataflow")
print("build_exit", built.returncode, "seconds", round(time.time() - t0))
if built.returncode != 0:
    print("docker_said", last_line(built))
    quiet_exit("The image did not build: read the line above, fix it, and run this lab again.")
up = compose("up", "-d")
print("compose_up_exit", up.returncode)
if up.returncode != 0:
    print("docker_said", last_line(up))
    quiet_exit("compose could not start the stack (port 8000 or 5432 taken?): read the line above.")
if not wait_health():
    print(compose("logs", "--tail", "20", "dataflow").stdout)
    quiet_exit("The container never answered /health: read its log above.")
print("docker_health", docker_health())
print(compose("ps", "--format", "{{.Service}} {{.Image}} {{.Status}}").stdout.strip())

# %%
print("cell", "lookup_and_park_from_the_container")
print("The first ticket builds the retrieval index inside the container; it takes most of a minute, the next ones do not.")
code, lookup = post({"ticket": TICKET_LOOKUP})
print("lookup_status", code)
print("lookup_reply", lookup.get("reply"))
code, parked = post({"ticket": TICKET_REFUND})
print("park_status", code)
print("parked", parked.get("parked"))
print("park_question", (parked.get("payload") or {}).get("question"))
tid = parked.get("thread_id")
print("park_thread", tid)

# %%
print("cell", "restart_the_container_and_approve")
before = compose("ps", "-q", "dataflow").stdout.strip()
restart = compose("restart", "dataflow")
print("compose_restart_exit", restart.returncode)
wait_health()
print("same_container_restarted", compose("ps", "-q", "dataflow").stdout.strip() == before)
code, done = post({"thread_id": tid, "resume": "approve"})
print("approve_status", code)
print("approve_reply", done.get("reply"))
row = compose("exec", "-T", "dataflow", "tail", "-n", "1", "dataflow/data/refunds.jsonl")
print("ledger_last_row", row.stdout.strip())

# %%
print("cell", "save_the_container_answer")
image = docker("inspect", "--format", "{{.Image}}", before).stdout.strip()
receipt = {
    "url": BASE + "/run",
    "image": image,
    "lookup": {"request": {"ticket": TICKET_LOOKUP}, "response": lookup},
    "park": {"request": {"ticket": TICKET_REFUND}, "response": parked},
    "approve_after_restart": {"request": {"thread_id": tid, "resume": "approve"}, "status": code, "response": done},
}
out = root / "deploy" / "runs" / "docker_request.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print("wrote", out.relative_to(root).as_posix(), "from the real container")

# %% [markdown]
# restore: the stack stays up for the next labs (stop it with docker compose --profile ship down);
# the broken image is removed. deploy/runs/docker_request.json is gitignored run output.

# %%
print("cell", "restore")
print("image_rm dataflow-desk:broken", docker("image", "rm", "-f", "dataflow-desk:broken").returncode)
print("stop the stack with: docker compose --profile ship down")
