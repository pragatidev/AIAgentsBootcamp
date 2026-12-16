"""Score the research agent's golden set through its door, against the thresholds the committed baseline was set from.

    python -m research_agent.golden http://127.0.0.1:8101
    python -m research_agent.golden http://127.0.0.1:8101 --write research_agent/reports/golden_run.md

Four questions in golden.jsonl, each with the files its report must have read; the last one is a question the
knowledge base cannot answer, so it has none and is scored by the sensor alone. Two numbers:

    sensor_green       rows whose sensor verdict is PASS, of all rows
    must_read_recall   of the must-read files across the answerable rows, the share the runs read

The thresholds are in golden_thresholds.toml and came from three real runs (golden_baseline.md says which). The body
of a report is not scored: no number here says the themes are right. Exit 1 when a number is under its threshold.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from research_agent.smoke import call

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "golden.jsonl"
THRESHOLDS = HERE / "golden_thresholds.toml"


def load_rows(path: Path = GOLDEN) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def score(rows: list[dict], answers: list[dict]) -> dict:
    """The two numbers and a line per row, from the door's answers. No model."""
    per_row, hits, wanted, green = [], 0, 0, 0
    for row, answer in zip(rows, answers):
        read = set(answer.get("files_read") or [])
        must = list(row.get("must_read") or [])
        got = [name for name in must if name in read]
        hits += len(got)
        wanted += len(must)
        ok = bool((answer.get("sensor") or {}).get("ok"))
        green += ok
        per_row.append({
            "id": row["id"], "sensor": "PASS" if ok else "FAIL", "must_read": must, "read_of_those": got,
            "files_read": sorted(read), "seconds": answer.get("seconds"), "status": answer.get("status", 200),
        })
    return {
        "rows": len(rows),
        "sensor_green": round(green / len(rows), 3) if rows else 0.0,
        "must_read_recall": round(hits / wanted, 3) if wanted else 1.0,
        "per_row": per_row,
    }


def thresholds(path: Path = THRESHOLDS) -> dict[str, float]:
    return {k: float(v) for k, v in tomllib.loads(path.read_text(encoding="utf-8"))["min"].items()}


def verdicts(result: dict, floors: dict[str, float]) -> dict[str, bool]:
    return {name: float(result[name]) >= floor for name, floor in floors.items()}


def render(result: dict, model: str, seconds: float) -> str:
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(HERE), capture_output=True, text=True,
                            check=False).stdout.strip() or "unknown"
    lines = [
        f"date: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}",
        f"commit: {commit}",
        f"model: {model}",
        f"rows: {result['rows']}",
        f"seconds: {seconds:.1f}",
        f"sensor_green {result['sensor_green']:.3f}",
        f"must_read_recall {result['must_read_recall']:.3f}",
        "",
    ]
    for row in result["per_row"]:
        lines.append(f"{row['id']} sensor={row['sensor']} must_read={row['must_read']} read={row['files_read']}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score the research golden set through the door.")
    parser.add_argument("base", nargs="?", default="http://127.0.0.1:8101")
    parser.add_argument("--write", default=None, help="also write this run's numbers to a file")
    args = parser.parse_args(argv)
    base = args.base.rstrip("/")
    rows = load_rows()
    answers, model = [], "unknown"
    start = time.perf_counter()
    for row in rows:
        t0 = time.perf_counter()
        status, body = call("POST", base + "/report", {"question": row["question"]})
        body = dict(body) if isinstance(body, dict) else {}
        body["status"] = status
        model = body.get("model") or model
        answers.append(body)
        sensor = (body.get("sensor") or {}).get("ok")
        why = "" if sensor else " | " + str((body.get("sensor") or {}).get("why") or body.get("detail") or "")
        print(f"row {row['id']} status {status} {time.perf_counter() - t0:.1f} s sensor "
              f"{'PASS' if sensor else 'FAIL'} read {body.get('files_read')}{why}", flush=True)
    seconds = time.perf_counter() - start
    result = score(rows, answers)
    floors = thresholds()
    passed = verdicts(result, floors)
    for name, floor in floors.items():
        print(f"{name} {result[name]:.3f} threshold {floor:.3f} verdict {'PASS' if passed[name] else 'FAIL'}")
    print(f"golden rows {result['rows']} seconds {seconds:.1f} model {model}")
    if args.write:
        out = Path(args.write)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render(result, model, seconds), encoding="utf-8")
        print("wrote", out.as_posix())
    return 0 if all(passed.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
