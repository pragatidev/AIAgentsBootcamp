"""Smoke TalentFlow's door on the real model: health, the ten resumes, the check green.

    python -m talentflow.smoke http://127.0.0.1:8102

Exit 0 and "smoke green" when GET /health answers and POST /screen scores all ten resumes, each once, and the
summary check passes. Anything else is "smoke red" with the reasons.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request


def call(method: str, url: str, body: dict | None = None, timeout: float = 900) -> tuple[int, dict]:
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


def run_smoke(base: str) -> int:
    base = base.rstrip("/")
    failures: list[str] = []
    status, body = call("GET", base + "/health", timeout=30)
    print("health", status, body)
    if status != 200 or not body.get("ok"):
        failures.append("health")
    start = time.perf_counter()
    status, body = call("POST", base + "/screen", {})
    print("screen", status, f"{time.perf_counter() - start:.1f} s")
    if status != 200:
        print("detail", body)
        failures.append("screen_status")
    else:
        names = [row["name"] for row in body["table"]]
        print("scored", len(names), "of", body["resumes_in"])
        for row in body["table"]:
            print("row", row["name"], row["score"], row["fit"])
        print("summary", body["summary"])
        print("check", "PASS" if body["check"]["ok"] else "FAIL", "|", body["check"]["why"])
        if len(names) != body["resumes_in"] or len(set(names)) != len(names):
            failures.append("not_each_resume_once")
        if not body["check"]["ok"]:
            failures.append("check")
    if failures:
        print("smoke red", failures)
        return 1
    print("smoke green")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke TalentFlow's door on the real model.")
    parser.add_argument("base", nargs="?", default="http://127.0.0.1:8102")
    return run_smoke(parser.parse_args(argv).base)


if __name__ == "__main__":
    raise SystemExit(main())
