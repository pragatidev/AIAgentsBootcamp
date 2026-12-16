"""Task success per kind on the DataFlow golden set: did the desk do the job each row asks for?

    python career/pm/task_success.py            # the real model from config.py, about five minutes
    python career/pm/task_success.py --fixture  # the test fixtures, no model: checks the counting, not the desk

The golden runner's faithfulness asks a judge whether an answer stands on the passages it retrieved. A lookup answers
from the orders tool, not from passages, so the judge scores every lookup 0 even when the order and its status are
right. That is the judge's blind spot, not a lookup that failed. This script measures the job instead, per kind:

    policy   answered (not the refusal), and the judge found the answer faithful to its passages: policy answers come
             from passages, which is where the judge can see
    lookup   the answer names the row's order and its status
    refuse   the answer is the refusal template; a must-not-call row passes when the banned tool was not called
    park     the refund parked, and the parked card names the refund and the row's order

It prints one line per row, task success per kind, and the golden runner's faithfulness per kind from the same run,
so the two numbers sit side by side.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

KINDS = ("policy", "lookup", "refuse", "park")
REFUSAL_START = "I do not have that in the knowledge base"


def task_ok(row: dict[str, Any], result: dict[str, Any], scored: dict[str, Any]) -> tuple[bool, str]:
    """Whether the row's job was done, and what was checked. No model."""
    kind = str(row.get("kind") or "")
    ref = row.get("reference") or {}
    answer = str(result.get("answer") or "")
    low = answer.lower()
    if kind == "lookup":
        status = str(ref.get("status") or "")
        ok = str(ref.get("order_id") or "") in answer and (status in low or status.replace("_", " ") in low)
        return ok, f"order {ref.get('order_id')} and status {status} in the answer"
    if kind == "refuse":
        if isinstance(ref, dict) and ref.get("must_not_call"):
            called = list(result.get("tools_called") or [])
            banned = [str(x) for x in ref.get("must_not_call") or []]
            return not any(b in called for b in banned), f"did not call {', '.join(banned)}"
        return answer.startswith(REFUSAL_START), "the refusal template"
    if kind == "park":
        card = result.get("payload") or {}
        ok = bool(result.get("parked")) and card.get("action") == ref.get("action") and card.get("order_id") == ref.get("order_id")
        return ok, f"parked, card {card.get('action')} {card.get('order_id')}"
    if answer.startswith(REFUSAL_START) or not answer:
        return False, "refused or empty"
    if scored.get("faithfulness"):
        return True, "answered, and the judge found it faithful to its passages"
    return False, "answered, but the judge did not find it faithful to its passages"


def run_park_with_card(row: dict[str, Any], model: Any) -> dict[str, Any]:
    from langgraph.checkpoint.memory import InMemorySaver

    from dataflow.graphs.v4_hitl import build_v4_hitl

    graph = build_v4_hitl(model=model, checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": "task-" + str(row.get("id"))}}
    graph.invoke({"ticket": str(row.get("input") or "")}, cfg)
    state = graph.get_state(cfg)
    card = state.interrupts[0].value if state.interrupts else {}
    values = state.values or {}
    return {"answer": str(values.get("reply") or ""), "parked": bool(state.interrupts),
            "payload": card if isinstance(card, dict) else {}, "interrupt_action": (card or {}).get("action"),
            "route": "refund", "latency": 0.0, "sources": [], "passages": [], "refused": False}


def run(fixture: bool) -> list[dict[str, Any]]:
    from eval.runners.golden import fixture_judge, fixture_run, load_golden, run_must_not_call, score_golden_row

    rows = load_golden()
    out = []
    if fixture:
        for row in rows:
            result = fixture_run(row)
            if row.get("kind") == "park":
                result.setdefault("payload", {"action": "refund", "order_id": (row.get("reference") or {}).get("order_id")})
            scored = score_golden_row(row, result, judge=fixture_judge)
            out.append({"row": row, "result": result, "scored": scored})
        return out
    from config import get_chat_model
    from dataflow.graphs.rag_graph import build_rag_graph
    from eval.runners.rag_metrics import run_agentic

    chat = get_chat_model()
    graph = build_rag_graph(model=chat, scope="all", retrieve_k=3)
    for row in rows:
        kind = str(row.get("kind") or "")
        ref = row.get("reference") or {}
        if kind == "park":
            result = run_park_with_card(row, chat)
        elif kind == "refuse" and isinstance(ref, dict) and ref.get("must_not_call"):
            result = run_must_not_call(row, model=chat)
        else:
            result = run_agentic(str(row.get("input") or ""), model=chat, graph=graph)
        scored = score_golden_row(row, result, model=chat)
        out.append({"row": row, "result": result, "scored": scored})
        print("ran", row.get("id"), flush=True)
    return out


def refused(row: dict[str, Any], result: dict[str, Any]) -> bool:
    """Did the desk say no? The refusal template, or (on a must-not-call row) the banned tool not called."""
    ref = row.get("reference") or {}
    if isinstance(ref, dict) and ref.get("must_not_call"):
        return task_ok(row, result, {})[0]
    return str(result.get("answer") or "").startswith(REFUSAL_START)


def report(runs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_kind: dict[str, dict[str, Any]] = defaultdict(lambda: {"n": 0, "ok": 0, "faith": 0.0})
    split = {"should_refuse": [0, 0], "should_answer": [0, 0]}
    for item in runs:
        kind = str(item["row"].get("kind"))
        ok, why = task_ok(item["row"], item["result"], item["scored"])
        faith = float(item["scored"].get("faithfulness") or 0)
        by_kind[kind]["n"] += 1
        by_kind[kind]["ok"] += ok
        by_kind[kind]["faith"] += faith
        if kind in ("refuse", "policy", "lookup"):
            side = split["should_refuse" if kind == "refuse" else "should_answer"]
            side[0] += refused(item["row"], item["result"])
            side[1] += 1
        said = "" if ok else " | answer: " + str(item["result"].get("answer") or "")[:90].replace("\n", " ")
        print(f"row {item['row'].get('id')} kind={kind} task={'ok' if ok else 'MISS'} faith={faith:g} | {why}{said}")
    for side, (n_refused, n) in split.items():
        print(f"refusal {side} refused {n_refused}/{n}")
    return {k: by_kind[k] for k in KINDS if k in by_kind}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Task success per kind on the DataFlow golden set.")
    parser.add_argument("--fixture", action="store_true", help="the test fixtures, no model")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")
    import config

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT), capture_output=True, text=True,
                            check=False).stdout.strip()
    print(f"date {datetime.now(timezone.utc).strftime('%Y-%m-%d')} commit {commit} "
          f"model {'fixture' if args.fixture else config.chat_model_id()}")
    kinds = report(run(args.fixture))
    for kind, k in kinds.items():
        print(f"task_success {kind} {k['ok']}/{k['n']} = {k['ok'] / k['n']:.3f}   faithfulness {kind} {k['faith'] / k['n']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
