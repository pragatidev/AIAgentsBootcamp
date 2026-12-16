"""Score TalentFlow's golden set through its door: fit bands on anchor resumes, and the pile's invariants.

    python -m talentflow.golden http://127.0.0.1:8102
    python -m talentflow.golden http://127.0.0.1:8102 --runs 3 --write talentflow/golden_run.md

Exact scores cannot be a golden set: the same resume scored 98 on one run and 95 on the next (2026-12-16). So each
anchor row in golden.jsonl says which fit and which score band the resume must land in, and the rule that puts it
there, read off the job description's required skills. The invariants row holds on every run: ten in, ten out, each
name once, scores from 0 to 100, a fit of strong, possible or no, the summary check green.

    anchors_in_band   anchor rows whose fit and score land in their band, of all anchor rows
    invariants        1.0 when every invariant held, else 0.0

The thresholds are in golden_thresholds.toml and came from three real runs (golden_baseline.md). Exit 1 when a run is
under a threshold.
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

from talentflow.smoke import call

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "golden.jsonl"
THRESHOLDS = HERE / "golden_thresholds.toml"
FITS = {"strong", "possible", "no"}


def load_rows(path: Path = GOLDEN) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def score_run(rows: list[dict], answer: dict) -> dict:
    """One door answer against the golden rows. No model."""
    table = {r["name"]: r for r in answer.get("table") or []}
    names = [r["name"] for r in answer.get("table") or []]
    lines, in_band, anchors = [], 0, 0
    for row in rows:
        if row["kind"] != "anchor":
            continue
        anchors += 1
        got = table.get(row["name"])
        ok = bool(got) and got["fit"] in row["fit"] and row["score_min"] <= int(got["score"]) <= row["score_max"]
        in_band += ok
        seen = f"{got['score']} {got['fit']}" if got else "missing"
        lines.append(f"{row['id']} {'IN' if ok else 'OUT'} band {row['fit']} {row['score_min']}-{row['score_max']} got {seen}")
    broken = []
    if len(names) != int(answer.get("resumes_in") or 0):
        broken.append(f"{len(names)} rows for {answer.get('resumes_in')} resumes")
    if len(set(names)) != len(names):
        broken.append("a name twice")
    for r in answer.get("table") or []:
        if not isinstance(r.get("score"), int) or not 0 <= r["score"] <= 100:
            broken.append(f"{r.get('name')} score {r.get('score')}")
        if r.get("fit") not in FITS:
            broken.append(f"{r.get('name')} fit {r.get('fit')}")
    if not (answer.get("check") or {}).get("ok"):
        broken.append("summary check: " + str((answer.get("check") or {}).get("why")))
    lines.append("pile " + ("HOLDS" if not broken else "BROKEN " + "; ".join(broken)))
    return {
        "anchors_in_band": round(in_band / anchors, 3) if anchors else 1.0,
        "invariants": 0.0 if broken else 1.0,
        "lines": lines,
    }


def thresholds(path: Path = THRESHOLDS) -> dict[str, float]:
    return {k: float(v) for k, v in tomllib.loads(path.read_text(encoding="utf-8"))["min"].items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score TalentFlow's golden set through the door.")
    parser.add_argument("base", nargs="?", default="http://127.0.0.1:8102")
    parser.add_argument("--runs", type=int, default=1, help="score this many runs of the pile, one after another")
    parser.add_argument("--write", default=None, help="also write the runs' numbers to a file")
    args = parser.parse_args(argv)
    rows = load_rows()
    floors = thresholds()
    failed, report, model = False, [], "unknown"
    for n in range(1, args.runs + 1):
        start = time.perf_counter()
        status, answer = call("POST", args.base.rstrip("/") + "/screen", {})
        seconds = time.perf_counter() - start
        if status != 200:
            print(f"run {n} status {status} {answer}")
            failed = True
            continue
        model = answer.get("model") or model
        result = score_run(rows, answer)
        print(f"run {n} {seconds:.1f} s")
        for line in result["lines"]:
            print("  " + line)
        report.append((n, seconds, result))
        for name, floor in floors.items():
            ok = result[name] >= floor
            failed = failed or not ok
            print(f"  {name} {result[name]:.3f} threshold {floor:.3f} verdict {'PASS' if ok else 'FAIL'}")
    print(f"golden runs {args.runs} model {model} verdict {'FAIL' if failed else 'PASS'}")
    if args.write:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(HERE), capture_output=True,
                                text=True, check=False).stdout.strip() or "unknown"
        text = [f"date: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}", f"commit: {commit}", f"model: {model}", ""]
        for n, seconds, result in report:
            text.append(f"run {n} seconds {seconds:.1f} anchors_in_band {result['anchors_in_band']:.3f} "
                        f"invariants {result['invariants']:.3f}")
            text += ["  " + line for line in result["lines"]]
        out = Path(args.write)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(text) + "\n", encoding="utf-8")
        print("wrote", out.as_posix())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
