"""Smoke the research agent's door on the real model: health, one question, the sensor green, the report on disk.

    python -m research_agent.smoke http://127.0.0.1:8101

Exit 0 and "smoke green" when GET /health answers, POST /report answers 200 with a report the door wrote to disk,
at least one file read, and the sensor's verdict PASS. Anything else is "smoke red" with the reasons.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

QUESTION = (
    "Why do customers complain about shipping delays, and which shipping policy lines apply? "
    "Write a short report with sources."
)


def call(method: str, url: str, body: dict | None = None, timeout: float = 600) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"raw": raw}
    except OSError as exc:
        return 0, {"raw": "no answer: " + type(exc).__name__ + ": " + str(exc)}


def run_smoke(base: str, question: str = QUESTION) -> int:
    base = base.rstrip("/")
    failures: list[str] = []
    status, body = call("GET", base + "/health", timeout=30)
    print("health", status, body)
    if status != 200 or not body.get("ok"):
        failures.append("health")
    start = time.perf_counter()
    status, body = call("POST", base + "/report", {"question": question})
    print("report", status, f"{time.perf_counter() - start:.1f} s")
    if status != 200:
        print("detail", body)
        failures.append("report_status")
    else:
        print("report_path", body.get("report_path"), "written", body.get("written"))
        print("files_read", body.get("files_read"))
        print("files_cited", body.get("files_cited"))
        print("sensor", "PASS" if body["sensor"]["ok"] else "FAIL", "|", body["sensor"]["why"])
        if not body.get("written"):
            failures.append("no_report_on_disk")
        if not body.get("files_read"):
            failures.append("read_nothing")
        if not body["sensor"]["ok"]:
            failures.append("sensor")
    if failures:
        print("smoke red", failures)
        return 1
    print("smoke green")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke the research agent's door on the real model.")
    parser.add_argument("base", nargs="?", default="http://127.0.0.1:8101")
    args = parser.parse_args(argv)
    return run_smoke(args.base)


if __name__ == "__main__":
    raise SystemExit(main())
