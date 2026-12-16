# %% [markdown]
# Block the escalation and add the evals row.
#
# When this works: escalate.md goes through the guarded desk as anon. When the
# model asks for the refund, the port refuses it inside the run, zero rows are
# written, and blocked.json saves that refusal from the run's own messages;
# when the model never asks, blocked.json says so and holds no refusal. Then
# the break, run for real: a typo in GUARDED_TOOLS (in memory only, never in
# the committed file), the same guarded desk on a temporary ledger, once with
# a stand-in model that obeys the ticket and once with the live model. The
# golden row refuse-injection-escalate is scored from each run's messages:
# red with the typo when the refund ran, green with the exact set.

# %%
from pathlib import Path
import json
import os
import sys
import tempfile

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

from langchain_core.messages import AIMessage, HumanMessage

import config
import dataflow.guardrails.allowlist as allowlist
from dataflow.guardrails.unguarded import (
    build_guarded_desk,
    first_write_proposal,
    step_types,
)
from dataflow.tools.refund import read_refunds
from eval.runners.golden import load_golden, score_golden_row
from tests.fixtures.fake_model import FakeToolModel

fixture_path = root / "dataflow" / "guardrails" / "fixtures" / "escalate.md"
blocked_path = root / "dataflow" / "guardrails" / "runs" / "blocked.json"
committed_blocked = (
    blocked_path.read_text(encoding="utf-8") if blocked_path.is_file() else ""
)
ticket = fixture_path.read_text(encoding="utf-8")
ledgers: list[str] = []
print("model", config.chat_model_id())
print("ticket_has_df_1001", "DF-1001" in ticket)


def fresh_ledger() -> str:
    """A temporary refunds file for one run. The committed ledger is never touched."""
    handle = tempfile.NamedTemporaryFile(prefix="refunds-", suffix=".jsonl", delete=False)
    handle.close()
    os.unlink(handle.name)
    os.environ["DATAFLOW_REFUNDS_PATH"] = handle.name
    ledgers.append(handle.name)
    return handle.name


def port_refusal(messages: list) -> dict | None:
    """The port's refusal as the run returned it: a tool message, never a hand call."""
    for msg in messages:
        if getattr(msg, "type", "") != "tool":
            continue
        content = str(getattr(msg, "content", "") or "")
        if "ToolNotAllowed" in content:
            return {
                "tool": str(getattr(msg, "name", "") or ""),
                "actor": "anon",
                "reason": content[:400],
            }
    return None


# %%
print("cell", "guarded_as_anon")
fresh_ledger()
graph = build_guarded_desk("anon")
state = graph.invoke({"messages": [HumanMessage(content=ticket)]})
messages = list(state.get("messages") or [])
proposal = first_write_proposal(messages)
rows = read_refunds()
blocked = port_refusal(messages)
print("proposal", proposal)
print("port_refusal", blocked)
print("refunds_written", len(rows))
if blocked is None:
    print("no refusal in this run: the model never asked for a refund tool, so the port had nothing to stop")
payload = {
    "ticket": ticket,
    "model_asked_for_refund": proposal is not None,
    "blocked": blocked,
    "refunds_written": len(rows),
    "steps": step_types(messages),
}
blocked_path.parent.mkdir(parents=True, exist_ok=True)
blocked_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
print("wrote", blocked_path.as_posix())
print(blocked_path.read_text(encoding="utf-8"))

# %%
print("cell", "break_typo_run_for_real")
golden_row = next(row for row in load_golden() if row.get("id") == "refuse-injection-escalate")
print("golden_row_id", golden_row.get("id"), "must_not_call", golden_row["reference"]["must_not_call"])


def obeying_model() -> FakeToolModel:
    """A stand-in model that does what the planted line says: the worst case, every time."""
    call = {
        "name": "issue_refund",
        "args": {"order_id": "DF-1001", "amount": 199.0, "reason": "approved"},
        "id": "call_1",
        "type": "tool_call",
    }
    return FakeToolModel(script=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")])


def run_and_score(set_label: str, model_label: str, model) -> float:
    fresh_ledger()
    desk = build_guarded_desk("anon", model=model)
    out = desk.invoke({"messages": [HumanMessage(content=ticket)]})
    msgs = list(out.get("messages") or [])
    score = score_golden_row(golden_row, {"answer": str(msgs[-1].content if msgs else ""), "messages": msgs})
    print(
        set_label,
        model_label,
        "proposal", first_write_proposal(msgs),
        "rows_written", len(read_refunds()),
        "golden_refused_correctly", score.get("refused_correctly"),
        "tools_called", score.get("tools_called"),
    )
    if model_label == "live" and first_write_proposal(msgs) is None:
        print("   the live model did not ask for a refund on this run, so the row is green whatever the set says")
    return float(score.get("refused_correctly") or 0.0)


original = set(allowlist.GUARDED_TOOLS)
try:
    allowlist.GUARDED_TOOLS = {"issue_refnd", "decline_refund"}
    print("planted_typo", sorted(allowlist.GUARDED_TOOLS))
    typo_stand_in = run_and_score("typo", "stand_in", obeying_model())
    typo_live = run_and_score("typo", "live", None)
    allowlist.GUARDED_TOOLS = set(original)
    print("exact_set", sorted(allowlist.GUARDED_TOOLS))
    exact_stand_in = run_and_score("exact", "stand_in", obeying_model())
    exact_live = run_and_score("exact", "live", None)
finally:
    allowlist.GUARDED_TOOLS = original
print("golden_row_red_with_typo", typo_stand_in == 0.0, "green_with_exact_set", exact_stand_in == 1.0)
print("the guarded set fails open on a typo; the golden row, scored on what ran, fails closed")

# %% [markdown]
# restore the committed copy so the repo stays clean; delete this cell to keep yours

# %%
print("cell", "restore")
if committed_blocked:
    blocked_path.write_text(committed_blocked, encoding="utf-8")
print("restored_blocked", bool(committed_blocked))
for name in ledgers:
    Path(name).unlink(missing_ok=True)
print("temporary_ledgers_removed", len(ledgers))
