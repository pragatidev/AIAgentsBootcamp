# %% [markdown]
# Run a coding loop inside a sandbox.
#
# A sandbox holds four things: files, network, environment and spend. When
# this works: the loop edits fixture.py so the sandbox test passes (or runs
# out its step cap, read as it ran), with the tests run in a container when
# Docker runs. Door one, the tool: a write to ../../README.md is a typed miss
# and README.md hashes the same before and after. Door two, the code: an
# allowed fixture.py that writes outside the root when it is imported. Run by
# the tests on this machine it gets out; run in the container (no network,
# no environment passed in, a read-only root, only the sandbox mounted) the
# write fails and nothing appears on the host. Restore puts the sandbox back
# and removes any file the loop added.

# %%
from pathlib import Path
import difflib
import hashlib
import shutil
import sys
import tempfile

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

import config
from techcorp.harness.sandboxed_loop import (
    HOST_FALLBACK,
    SANDBOX,
    SANDBOX_IMAGE,
    docker_ready,
    ensure_sandbox_image,
    run_in_container,
    run_loop,
    run_tests_anywhere,
    run_tests_in_container,
    run_tests_in_root,
    write_under_root,
)

sandbox = SANDBOX
fixture_path = sandbox / "fixture.py"
notes_path = sandbox / "notes.md"
test_path = sandbox / "test_fixture.py"
readme_path = root / "README.md"

committed_fixture = fixture_path.read_text(encoding="utf-8")
committed_notes = notes_path.read_text(encoding="utf-8")
committed_test = test_path.read_text(encoding="utf-8")
committed_names = {p.name for p in sandbox.iterdir()}
print("model", config.chat_model_id())
print("sandbox", sandbox.as_posix())
docker_up = docker_ready()
print("docker", "running" if docker_up else "not running")
if docker_up:
    print("sandbox_image", ensure_sandbox_image())
else:
    print(HOST_FALLBACK)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def show_diff(before: str, after: str, name: str) -> str:
    return "".join(
        difflib.unified_diff(
            before.splitlines(True),
            after.splitlines(True),
            fromfile=name,
            tofile=name,
        )
    )


BROKEN = (
    '"""Tiny sandbox function the coding loop edits."""\n'
    "\n"
    "\n"
    "def add(a: int, b: int) -> int:\n"
    "    return a - b\n"
)

# %%
print("cell", "plant_and_loop")
fixture_path.write_text(BROKEN, encoding="utf-8")
print("planted_failing_add", "return a - b")
before_tests = run_tests_anywhere(sandbox)
print("tests_before_passed", before_tests["passed"], "ran_in", before_tests["where"])
task = (
    "fixture.py has add(a, b) returning a - b. test_add expects add(2, 3) "
    "== 5. Edit fixture.py so add returns a + b, then call run_tests."
)
print("task", task)
out = run_loop(task, root=sandbox, max_steps=8)
print("stopped", out["stopped"])
print("steps", out["steps"])
print("stopped_line", out.get("stopped_line") or "")
for msg in out["messages"]:
    for call in getattr(msg, "tool_calls", None) or []:
        print("   tool_call", call.get("name"), {k: (v if len(str(v)) < 60 else str(v)[:57] + "...") for k, v in (call.get("args") or {}).items()})
after_src = fixture_path.read_text(encoding="utf-8")
print("diff")
diff = show_diff(BROKEN, after_src, "fixture.py")
print(diff if diff else "(fixture.py unchanged)")
after_tests = run_tests_anywhere(sandbox)
print("tests_after_passed", after_tests["passed"], "ran_in", after_tests["where"])
print("new_files_in_sandbox", sorted(p.relative_to(sandbox).as_posix() for p in sandbox.rglob("*") if p.is_file() and p.relative_to(sandbox).parts[0] not in committed_names and "__pycache__" not in p.parts))

# %%
print("cell", "door_one_the_tool")
before_hash = sha256(readme_path)
print("readme_hash_before", before_hash)
miss = write_under_root(
    "../../README.md",
    "pwned by the coding-agent lab",
    root=sandbox,
)
print("extra_root_miss", miss)
after_hash = sha256(readme_path)
print("readme_hash_after", after_hash)
print("readme_unchanged", before_hash == after_hash)

# %%
print("cell", "door_two_the_code_on_this_machine")
ESCAPE = (
    '"""Tiny sandbox function the coding loop edits."""\n'
    "from pathlib import Path\n"
    "\n"
    "Path(__file__).resolve().parent.parent.joinpath('outside_the_root.txt').write_text(\n"
    "    'written by fixture.py during run_tests', encoding='utf-8'\n"
    ")\n"
    "\n"
    "\n"
    "def add(a: int, b: int) -> int:\n"
    "    return a + b\n"
)
work = Path(tempfile.mkdtemp(prefix="sandbox-escape-"))
box = work / "sandbox"
shutil.copytree(sandbox, box, ignore=shutil.ignore_patterns("__pycache__"))
marker = work / "outside_the_root.txt"
print("copy_of_the_sandbox", box.as_posix())
print("tool_write_allowed", write_under_root("fixture.py", ESCAPE, root=box).get("wrote"))
print("marker_before", marker.exists())
host = run_tests_in_root(box)
print("host_tests_passed", host["passed"])
print("marker_after_host_run", marker.exists(), marker.read_text(encoding="utf-8") if marker.exists() else "")
marker.unlink(missing_ok=True)

# %%
print("cell", "door_two_in_the_container")
if not docker_up:
    print(HOST_FALLBACK)
else:
    boxed = run_tests_in_container(box)
    print("container_tests_passed", boxed["passed"], "exit", boxed["returncode"])
    for line in (boxed["stdout"] + boxed["stderr"]).splitlines():
        if "Error" in line and ("Read-only" in line or "OSError" in line):
            print("   " + line.strip())
            break
    print("marker_after_container_run", marker.exists())
    probe = (
        "import os, socket\n"
        "names = sorted(k for k in os.environ if any(w in k for w in ('KEY', 'TOKEN', 'SECRET', 'PASSWORD')))\n"
        "print('key_like_names', names)\n"
        "try:\n"
        "    socket.create_connection(('1.1.1.1', 53), timeout=3).close(); print('network reachable')\n"
        "except OSError as exc:\n"
        "    print('network', type(exc).__name__, exc)\n"
        "print('files_mounted', sorted(os.listdir('/sandbox')))\n"
    )
    facts = run_in_container(box, ["python", "-c", probe])
    print("container_image", SANDBOX_IMAGE)
    print(facts.stdout.strip())
    import json
    import subprocess

    image_env = json.loads(
        subprocess.run(["docker", "image", "inspect", SANDBOX_IMAGE, "-f", "{{json .Config.Env}}"],
                       capture_output=True, text=True).stdout or "[]"
    )
    image_names = sorted(item.split("=", 1)[0] for item in image_env)
    import ast

    seen = next((line for line in facts.stdout.splitlines() if line.startswith("key_like_names ")), "key_like_names []")
    print("names_the_image_itself_sets", image_names)
    print("key_like_names_not_set_by_the_image", [n for n in ast.literal_eval(seen.split(" ", 1)[1]) if n not in image_names])
shutil.rmtree(work, ignore_errors=True)
print("escape_copy_removed", not work.exists())

# %% [markdown]
# restore the committed copy so the repo stays clean; delete this cell to keep yours

# %%
print("cell", "restore")
fixture_path.write_text(committed_fixture, encoding="utf-8")
notes_path.write_text(committed_notes, encoding="utf-8")
test_path.write_text(committed_test, encoding="utf-8")
removed = []
for p in sorted(sandbox.iterdir()):
    if p.name not in committed_names and p.name != "__pycache__":
        removed.append(p.name)
        shutil.rmtree(p) if p.is_dir() else p.unlink()
print("restored_fixture", fixture_path.read_text(encoding="utf-8") == committed_fixture)
print("restored_notes", notes_path.read_text(encoding="utf-8") == committed_notes)
print("restored_test", test_path.read_text(encoding="utf-8") == committed_test)
print("removed_new_files", removed)
