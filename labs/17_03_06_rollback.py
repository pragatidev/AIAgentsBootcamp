# %% [markdown]
# A real rollback, by tag, and the on-call runbook.
#
# When this works, on the real model in Docker: the image that passes the
# smoke test is tagged dataflow-desk:previous; a bad image (Dockerfile.broken)
# is deployed under the live tag and the smoke test goes red; live is pointed
# back at previous, the service is recreated, and the smoke test is green, with
# the container running the previous image's id. Docker Desktop and Ollama on
# this machine; the stack is the one the Docker lab started, and it stays up.

# %%
from pathlib import Path
import sys
import time
import urllib.request
import subprocess

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

from deploy.smoke import run_smoke
from labs._quiet_exit import quiet_exit

BASE = "http://127.0.0.1:8000"
runbook = root / "deploy" / "RUNBOOK.md"
tenant = root / "deploy" / "second_tenant.md"
print("runbook_path", runbook.as_posix())
print(runbook.read_text(encoding="utf-8"))
print("rollback_row")
print(tenant.read_text(encoding="utf-8"))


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


def image_id(ref: str) -> str:
    found = docker("image", "inspect", "--format", "{{.Id}}", ref)
    return found.stdout.strip() if found.returncode == 0 else ""


def running_image() -> str:
    cid = compose("ps", "-q", "dataflow").stdout.strip()
    return docker("inspect", "--format", "{{.Image}}", cid).stdout.strip() if cid else ""


def short(image: str) -> str:
    return image.replace("sha256:", "")[:12]


def wait_health(seconds: int = 120) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(BASE + "/health", timeout=3) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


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
print("cell", "deploy_the_good_image_and_keep_it_as_previous")
built = compose("build", "dataflow")
print("build_exit", built.returncode)
if built.returncode != 0:
    print("docker_said", last_line(built))
    quiet_exit("The image did not build: read the line above, fix it, and run this lab again.")
print("tag_previous", docker("tag", "dataflow-desk:live", "dataflow-desk:previous").returncode)
up = compose("up", "-d")
print("compose_up_exit", up.returncode)
print("health_ok", wait_health())
print("previous", short(image_id("dataflow-desk:previous")), "live", short(image_id("dataflow-desk:live")),
      "running", short(running_image()))
print("smoke_exit", run_smoke(BASE))

# %%
print("cell", "break_a_bad_image_under_the_live_tag")
bad = docker("build", "-f", "Dockerfile.broken", "-t", "dataflow-desk:live", ".")
print("bad_build_exit", bad.returncode)
up = compose("up", "-d", "dataflow")
print("deploy_exit", up.returncode, last_line(up))
time.sleep(10)
print("previous", short(image_id("dataflow-desk:previous")), "live", short(image_id("dataflow-desk:live")),
      "running", short(running_image()))
print(compose("ps", "-a", "--format", "{{.Service}} {{.Status}}").stdout.strip())
print("smoke_exit", run_smoke(BASE))

# %%
print("cell", "fix_roll_back_by_tag")
print("tag_live_back", docker("tag", "dataflow-desk:previous", "dataflow-desk:live").returncode)
up = compose("up", "-d", "dataflow")
print("rollback_exit", up.returncode, last_line(up))
print("health_ok", wait_health())
print("previous", short(image_id("dataflow-desk:previous")), "live", short(image_id("dataflow-desk:live")),
      "running", short(running_image()))
print("running_is_previous", running_image() == image_id("dataflow-desk:previous"))
print("smoke_exit", run_smoke(BASE))

# %% [markdown]
# restore: live points at the good image again and the stack stays up; stop it with
# docker compose --profile ship down. The bad image has no tag left: docker image prune removes it.

# %%
print("cell", "restore")
print(compose("ps", "--format", "{{.Service}} {{.Image}} {{.Status}}").stdout.strip())
