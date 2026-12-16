# %% [markdown]
# Write a guide against the diagnosed DataFlow miss, then give it the fact it needs.
#
# The ledger starts as the shop left it: DF-1010 came back, and its refund on
# return is already written. When this works, T-3005 ("billed twice") runs
# with no guide, the vague guide and the tight guide, and each run prints the
# refund rows it added. Then the lookup result also shows the refunds on file
# for the order (show_ledger), and the same ticket runs with no guide and with
# the tight guide. The last run is saved to harness/runs/guide_pass.json.

# %%
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

import config
from dataflow.agent.harness_loop import (
    clear_refunds,
    load_ticket,
    run_desk,
    save_run,
    seed_return_refund,
)
from dataflow.tools.refund import read_refunds
from harness.guides import VAGUE_GUIDE, load_guide

ticket = load_ticket("T-3005")
print("model", config.chat_model_id())
print("ticket_id", ticket["ticket_id"])
print("ticket_text", ticket["text"])
print("agents_map", (root / "AGENTS.md").read_text(encoding="utf-8"))
print("tight_guide")
print(load_guide("no_repeat_refund.md"))
print("vague_guide", VAGUE_GUIDE)

results = {}


def run_mode(mode: str, **desk) -> None:
    clear_refunds()
    start = seed_return_refund("DF-1010")
    print("=== mode", mode)
    print("ledger_starts_with", start)
    out = run_desk(ticket["text"], max_steps=8, cap_enabled=True, **desk)
    rows = read_refunds()
    added = rows[1:]
    results[mode] = {"start": start, "rows": rows, "new_rows": len(added), "out": out}
    print("stop_reason", out["stop_reason"])
    print("refund_rows", len(rows), "new_rows", len(added))
    for row in added:
        print("new_refund_row", row)
    print("steps", [(s["n"], s["proposal"]["tool"]) for s in out["steps"]])


# %%
print("cell", 1)
for mode in ("none", "vague", "tight"):
    run_mode(mode, guide_mode=mode)

# %% [markdown]
# The tight guide says "read the refunds already written for this order", and
# nothing the desk can call shows them. Put them in the lookup result.

# %%
print("cell", 2)
run_mode("ledger_none", guide_mode="none", show_ledger=True)
run_mode("ledger_tight", guide_mode="tight", show_ledger=True)
for step in results["ledger_tight"]["out"]["steps"]:
    if step["proposal"]["tool"] == "lookup_order":
        print("lookup_with_ledger", step["result"])
        break
print("new_rows_per_mode", {mode: r["new_rows"] for mode, r in results.items()})

# %%
print("cell", 3)
last = results["ledger_tight"]
payload = {
    "ticket_id": ticket["ticket_id"],
    "ticket": ticket["text"],
    "order_id": "DF-1010",
    "guide_mode": "tight",
    "show_ledger": True,
    "model_id": config.chat_model_id(),
    "ledger_at_start": [last["start"]],
    "new_rows_this_run": last["new_rows"],
    "refund_count": len(last["rows"]),
    "refunds": last["rows"],
    "steps": last["out"]["steps"],
    "stop_reason": last["out"]["stop_reason"],
    "note": (
        "Tight guide, refunds on file in the lookup result. The ledger started "
        "with DF-1010's refund on return. Real model from config.get_chat_model()."
    ),
}
dest = root / "harness" / "runs" / "guide_pass.json"
committed_run = dest.read_text(encoding="utf-8") if dest.is_file() else ""
save_run(dest, payload)
print("wrote", dest.as_posix())
print("guide_pass_new_rows", last["new_rows"])

# %% [markdown]
# restore the committed copy so the repo stays clean; delete this cell to keep yours

# %%
print("cell", "restore")
if committed_run:
    dest.write_text(committed_run, encoding="utf-8")
clear_refunds()
print("restored_committed_run", bool(committed_run))
print("ledger_cleared", True)
