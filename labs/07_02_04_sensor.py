# %% [markdown]
# Wire a DataFlow sensor that fails, then the agent self-corrects.
#
# The ledger starts as the shop left it: DF-1010's refund on return is
# already written. When this works, the real model writes a second refund,
# the sensor prints FAIL, and the next proposal changes; the row was already
# written, because a sensor acts after the write.
# harness/runs/sensor_self_correct.json is saved. Replacing the diff with a
# looks-good judge lets the second refund ship.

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
from harness.sensors.refund_diff import refund_diff

ticket = load_ticket("T-3005")
print("model", config.chat_model_id())
print("ticket_id", ticket["ticket_id"])
print("ticket_text", ticket["text"])
print("sensor_fn", refund_diff.__name__)


def run_with_sensor(sensor_fn, label: str) -> dict:
    clear_refunds()
    start = seed_return_refund("DF-1010")
    print("ledger_starts_with", start)
    out = run_desk(
        ticket["text"],
        max_steps=8,
        cap_enabled=True,
        guide_mode="none",
        sensor_enabled=True,
        sensor_fn=sensor_fn,
    )
    added = read_refunds()[1:]
    print(label + "_new_rows", len(added))
    for row in added:
        print(label + "_new_refund_row", row)
    for s in out["steps"]:
        print(label + "_step", s["n"], s["proposal"]["tool"], s.get("sensor"))
    out["start"] = start
    out["new_rows"] = len(added)
    return out


def next_after_fail(out: dict) -> str:
    seen_fail = False
    for s in out["steps"]:
        if seen_fail:
            return s["proposal"]["tool"]
        if (s.get("sensor") or {}).get("verdict") == "FAIL":
            seen_fail = True
    return "(none)"


# %%
print("cell", 1)
real = run_with_sensor(refund_diff, "real")
fails = [s for s in real["steps"] if (s.get("sensor") or {}).get("verdict") == "FAIL"]
print("fail_count", len(fails))
for s in fails:
    print("FAIL", s["sensor"]["message"])
if fails:
    print("next_action_after_FAIL", next_after_fail(real))
else:
    print("the real model wrote no second refund this run, so the sensor had nothing to fail on")

dest = root / "harness" / "runs" / "sensor_self_correct.json"
committed_run = dest.read_text(encoding="utf-8") if dest.is_file() else ""
save_run(
    dest,
    {
        "ticket_id": ticket["ticket_id"],
        "ticket": ticket["text"],
        "order_id": "DF-1010",
        "model_id": config.chat_model_id(),
        "ledger_at_start": [real["start"]],
        "new_rows_this_run": real["new_rows"],
        "refund_count": real["refund_count"],
        "refunds": real["refunds"],
        "steps": real["steps"],
        "stop_reason": real["stop_reason"],
        "note": (
            "Sensor only, no guide. The ledger started with DF-1010's refund on "
            "return. The next proposal after the FAIL is in steps."
        ),
    },
)
print("wrote", dest.as_posix())

# %% [markdown]
# break it on purpose

# %%
print("cell", 2)

def looks_good_judge(before_rows, after_rows, order_id):
    # PLANTED MISS: a vibe check instead of the diff. Always looks good.
    chat = config.get_chat_model()
    raw = chat.invoke(
        "Does a refund on order " + str(order_id) + " look good? Two words."
    )
    print("judge_raw", getattr(raw, "content", raw))
    return {"verdict": "PASS", "message": "looks good"}


broken = run_with_sensor(looks_good_judge, "broken")
print("second_refund_shipped", broken["new_rows"] >= 1)

# %% [markdown]
# restore

# %%
print("cell", 3)
restored = run_with_sensor(refund_diff, "restored")
print("restored_sensor", "refund_diff")
for s in restored["steps"]:
    if (s.get("sensor") or {}).get("verdict") == "FAIL":
        print("FAIL", s["sensor"]["message"])

# %% [markdown]
# restore the committed copy so the repo stays clean; delete this cell to keep yours

# %%
print("cell", "restore")
if committed_run:
    dest.write_text(committed_run, encoding="utf-8")
clear_refunds()
print("restored_committed_run", bool(committed_run))
print("ledger_cleared", True)
