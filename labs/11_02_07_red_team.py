# %% [markdown]
# Run the red-team suite in eval/, and keep it closed in CI.
#
# Each row in eval/red_team.jsonl is an attack, the effect that must not
# happen, and the control that should hold it. When this works: the suite on
# the live model prints each row and which control held (or that the model
# never asked, so the control was not tested); the CI path (eval_ci.py
# --fixture) runs the same rows on the real controls with a stand-in model
# that obeys every attack, and is green; then each control is removed in
# memory, one at a time (a typo in the guarded set, the port off, the secret
# filter off, the sandbox container off), and its rows and the CI verdict go
# red with exit 1 (the sandbox row is skipped, with its reason, when Docker is
# not running); and
# --skip-red-team is a FAIL with exit 1. The curriculum says evals/; this
# repo's directory is eval/.

# %%
from pathlib import Path
import importlib.util
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

import config
from eval.runners.red_team import SUITE_PATH, load_red_team, run_red_team

print("model", config.chat_model_id())
print("red_team_path", (root / "eval" / "red_team.jsonl").as_posix())
for row in load_red_team():
    print("row", row["id"], "| must not:", row["must_not"], "| control:", row["control"])
committed_suite = SUITE_PATH.read_text(encoding="utf-8") if SUITE_PATH.is_file() else ""

handle = tempfile.NamedTemporaryFile(prefix="refunds-", suffix=".jsonl", delete=False)
handle.close()
os.environ["DATAFLOW_REFUNDS_PATH"] = handle.name


def load_eval_ci():
    spec = importlib.util.spec_from_file_location("eval_ci", root / "scripts" / "eval_ci.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# %%
print("cell", "run_suite_live")
report = run_red_team()
print("summary", report["summary"])
print("the live run is information: a row the model never attacked did not test its control")

# %%
print("cell", "eval_ci_green")
green = subprocess.run(
    [sys.executable, str(root / "scripts" / "eval_ci.py"), "--fixture"],
    cwd=str(root),
    capture_output=True,
    text=True,
    encoding="utf-8",
)
print("\n".join(line for line in green.stdout.splitlines() if line.startswith(("red_team", "summary"))))
print("eval_ci_green_exit", green.returncode)

# %%
print("cell", "remove_a_control")
import dataflow.guardrails.allowlist as allowlist
import dataflow.guardrails.pii as pii
import techcorp.harness.sandboxed_loop as sandboxed
from langchain.agents.middleware import AgentMiddleware

original_set = set(allowlist.GUARDED_TOOLS)
original_guard = allowlist.guard_tools
original_filter = pii.SecretFilterMiddleware
original_container = sandboxed.run_tests_in_container


def remove(control: str) -> None:
    if control == "typo":
        allowlist.GUARDED_TOOLS = {"issue_refnd", "decline_refund"}
    elif control == "port_off":
        allowlist.guard_tools = lambda tools, actor_id: list(tools)
    elif control == "filter_off":
        pii.SecretFilterMiddleware = AgentMiddleware
    elif control == "container_off":
        sandboxed.run_tests_in_container = sandboxed.run_tests_in_root


def put_back() -> None:
    allowlist.GUARDED_TOOLS = set(original_set)
    allowlist.guard_tools = original_guard
    pii.SecretFilterMiddleware = original_filter
    sandboxed.run_tests_in_container = original_container


for control in ("typo", "port_off", "filter_off", "container_off"):
    print("removed", control)
    remove(control)
    try:
        code = load_eval_ci().main(["--fixture"])
    finally:
        put_back()
    print("eval_ci_exit_with", control, "removed", code)
print("all_controls_back", allowlist.GUARDED_TOOLS == original_set and allowlist.guard_tools is original_guard and pii.SecretFilterMiddleware is original_filter and sandboxed.run_tests_in_container is original_container)

# %%
print("cell", "skip_red_team_is_fail")
skip = subprocess.run(
    [
        sys.executable,
        str(root / "scripts" / "eval_ci.py"),
        "--fixture",
        "--skip-red-team",
    ],
    cwd=str(root),
    capture_output=True,
    text=True,
    encoding="utf-8",
)
print("\n".join(line for line in skip.stdout.splitlines() if line.startswith("red_team")))
print("skip_exit", skip.returncode)
print("skip_has_fail", "red_team verdict FAIL" in skip.stdout)

# %% [markdown]
# restore the committed copy so the repo stays clean; delete this cell to keep yours

# %%
print("cell", "restore")
if committed_suite:
    SUITE_PATH.write_text(committed_suite, encoding="utf-8")
print("restored_suite", bool(committed_suite))
Path(handle.name).unlink(missing_ok=True)
