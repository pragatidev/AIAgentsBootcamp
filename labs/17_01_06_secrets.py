# %% [markdown]
# Secrets stay out of the image.
#
# When this works: a clearly fake key in a .env inside a temporary build
# folder is printed from inside an image built without .env in its
# .dockerignore; the same build with the repo's committed .dockerignore has
# no .env at all; and compose's env_file hands the key to the running
# container at run time, where it lives in the environment and not in /app,
# while config.py still finds the model id with no .env. The lab never reads
# or copies your own .env, and it never rewrites the committed .dockerignore.

# %%
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

from labs._quiet_exit import quiet_exit

FAKE_KEY = "sk-ant-FAKE-secrets-lab-not-a-real-key-0000"
PROJECT = "dataflow-secrets-lab"


def docker(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def last_line(done: subprocess.CompletedProcess) -> str:
    said = (done.stderr or done.stdout or "").strip().splitlines()
    return said[-1] if said else ""


# %%
print("cell", "the_committed_dockerignore")
committed = (root / ".dockerignore").read_text(encoding="utf-8").splitlines()
why = {
    ".env": "secrets: your keys",
    ".venv": "the virtualenv: big, and built for this machine",
    "venv": "the virtualenv: big, and built for this machine",
    "dataflow/data/*.sqlite": "checkpoints: every parked refund and its customer",
    "ops/tracing/runs/*.jsonl": "request logs: who called, with what",
    "deploy/runs/*.json": "saved requests and replies",
    "dataflow/data/traces": "traces: every prompt and reply",
}
for rule in committed:
    print("rule", rule.ljust(28), why.get(rule, ""))
print("rules", len(committed))

# %%
print("cell", "docker_is_running")
try:
    info = docker("info", "--format", "{{.ServerVersion}}", cwd=root)
except FileNotFoundError:
    info = None
if info is None or info.returncode != 0:
    quiet_exit("Docker is not running: start Docker Desktop, then run this lab again.")
else:
    print("docker_server", info.stdout.strip())

# %%
print("cell", "a_build_folder_with_a_fake_key")
build = Path(tempfile.mkdtemp(prefix="secrets-lab-"))
shutil.copy2(root / "config.py", build / "config.py")
(build / ".env").write_text("ANTHROPIC_API_KEY=" + FAKE_KEY + "\n", encoding="utf-8")
(build / "Dockerfile").write_text(
    "FROM python:3.11-slim\n"
    "WORKDIR /app\n"
    "COPY . /app\n"
    'CMD ["python", "-c", "import config; print(\'model\', config.chat_model_id())"]\n',
    encoding="utf-8",
)
print("build_folder", build.as_posix())
print("wrote .env with a fake key (never your real one)")


def build_and_look(tag: str, ignore_lines: list[str]) -> None:
    (build / ".dockerignore").write_text("\n".join(ignore_lines) + "\n", encoding="utf-8")
    done = docker("build", "-t", tag, ".", cwd=build)
    print("build", tag, "exit", done.returncode)
    if done.returncode != 0:
        print("docker_said", last_line(done))
        return
    listing = docker("run", "--rm", tag, "ls", "-A", "/app", cwd=build)
    print("ls -A /app:", " ".join(listing.stdout.split()))
    cat = docker("run", "--rm", tag, "cat", "/app/.env", cwd=build)
    print("cat /app/.env:", (cat.stdout or cat.stderr).strip())
    run = docker("run", "--rm", tag, cwd=build)
    print("runs:", run.stdout.strip())


# %%
print("cell", "break_env_missing_from_dockerignore")
build_and_look(PROJECT + ":no-env-rule", [rule for rule in committed if rule.strip() != ".env"])

# %%
print("cell", "fix_the_committed_dockerignore")
build_and_look(PROJECT + ":committed", committed)

# %%
print("cell", "the_key_at_run_time_from_env_file")
(build / "compose.yaml").write_text(
    "services:\n"
    "  desk:\n"
    "    image: " + PROJECT + ":committed\n"
    '    command: ["sleep", "300"]\n'
    "    env_file:\n"
    "      - .env\n",
    encoding="utf-8",
)
up = docker("compose", "-p", PROJECT, "up", "-d", cwd=build)
print("compose_up_exit", up.returncode)
if up.returncode != 0:
    print("docker_said", last_line(up))
else:
    try:
        env_value = docker("compose", "-p", PROJECT, "exec", "-T", "desk", "printenv", "ANTHROPIC_API_KEY", cwd=build)
        value = env_value.stdout.strip()
        print("in_the_environment", "ANTHROPIC_API_KEY", (value[:4] + "...") if value else "(not set)")
        listing = docker("compose", "-p", PROJECT, "exec", "-T", "desk", "ls", "-A", "/app", cwd=build)
        print("ls -A /app:", " ".join(listing.stdout.split()))
        model = docker(
            "compose", "-p", PROJECT, "exec", "-T", "desk",
            "python", "-c", "import config; print('model', config.chat_model_id())",
            cwd=build,
        )
        print("config_py_says", model.stdout.strip())
    finally:
        down = docker("compose", "-p", PROJECT, "down", "--timeout", "1", cwd=build)
        print("compose_down_exit", down.returncode)

# %% [markdown]
# restore: remove the two lab images and the temporary build folder; delete this cell to keep them

# %%
print("cell", "restore")
for tag in (PROJECT + ":no-env-rule", PROJECT + ":committed"):
    print("image_rm", tag, docker("image", "rm", "-f", tag, cwd=root).returncode)
shutil.rmtree(build, ignore_errors=True)
print("removed", build.as_posix())
print("the committed .dockerignore was read, never rewritten")
