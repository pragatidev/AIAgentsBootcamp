"""18.x career pages. No currency. No income claim words."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PAGES = [
    "career/pm/spec.md",
    "career/pm/metrics.md",
    "career/pm/gate_policy.md",
    "career/pm/cost_model.md",
    "career/pm/demo_script.md",
    "career/qa/test_plan.md",
]

PLAN_PATHS = [
    "tests/test_nodes_dataflow.py",
    "eval/golden.jsonl",
    "eval/load/replay.py",
    "eval/runners/faithfulness.py",
    "eval/ui/test_dataflow_chat.py",
]

TOOLS = (
    "lookup_order",
    "search_policy",
    "issue_refund",
    "decline_refund",
)

BANNED = re.compile(r"\b(earn|income|revenue|profit|guaranteed)\b", re.I)
CURRENCY = re.compile(r"[$€£¥₹¢]")


def test_every_page_exists():
    for rel in PAGES:
        path = ROOT / rel
        assert path.is_file(), rel


def test_no_currency_or_banned_word_under_career():
    roots = [ROOT / "career"]
    files: list[Path] = []
    for folder in roots:
        assert folder.is_dir(), folder
        files.extend(
            p
            for p in folder.rglob("*")
            if p.is_file() and p.suffix in {".md", ".py"}
        )
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()
        assert not CURRENCY.search(text), "currency in " + rel
        hit = BANNED.search(text)
        assert hit is None, "banned " + hit.group(1) + " in " + rel


def test_test_plan_rows_point_at_existing_paths():
    text = (ROOT / "career" / "qa" / "test_plan.md").read_text(encoding="utf-8")
    for rel in PLAN_PATHS:
        assert rel in text, rel
        assert (ROOT / rel).is_file(), rel


def test_spec_names_four_tools_with_read_or_write():
    text = (ROOT / "career" / "pm" / "spec.md").read_text(encoding="utf-8")
    lower = text.lower()
    for tool in TOOLS:
        assert tool in text, tool
    assert "read" in lower
    assert "write" in lower
    for tool in ("lookup_order", "search_policy"):
        block = _row_for(text, tool)
        assert "read" in block.lower(), tool
    for tool in ("issue_refund", "decline_refund"):
        block = _row_for(text, tool)
        assert "write" in block.lower(), tool


def _row_for(text: str, tool: str) -> str:
    for line in text.splitlines():
        if tool in line:
            return line
    return ""


def test_the_spec_gate_names_exactly_the_actors_the_code_allows():
    from harness.permissions import ALLOWED_REFUND_ACTORS

    actor = re.compile(r"\b(?:reviewer-\d+|desk-lead)\b")
    spec = (ROOT / "career" / "pm" / "spec.md").read_text(encoding="utf-8")
    gate = spec.split("## Gate", 1)[1].split("\n## ", 1)[0]
    assert set(actor.findall(gate)) == ALLOWED_REFUND_ACTORS
    assert "harness/permissions.py" in gate
    policy = (ROOT / "career" / "pm" / "gate_policy.md").read_text(encoding="utf-8")
    assert set(actor.findall(policy)) == ALLOWED_REFUND_ACTORS


def test_the_pm_pages_stand_on_files_a_fresh_clone_has():
    for rel in ("career/pm/metrics.md", "career/pm/cost_model.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "ops/cost_report.md" not in text, rel + " cites a git-ignored file"
    metrics = (ROOT / "career" / "pm" / "metrics.md").read_text(encoding="utf-8")
    assert "career/pm/task_success.py" in metrics
    task_row = next(line for line in metrics.splitlines() if line.startswith("| task success"))
    assert "faithfulness" not in task_row, "faithfulness is its own row, never task success"


def test_task_success_counts_the_job_per_kind_on_the_fixture():
    import subprocess
    import sys

    run = subprocess.run([sys.executable, "career/pm/task_success.py", "--fixture"], cwd=str(ROOT), capture_output=True,
                         text=True, encoding="utf-8", timeout=300, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
    lines = [line for line in run.stdout.splitlines() if line.startswith("task_success ")]
    assert [line.split()[1] for line in lines] == ["policy", "lookup", "refuse", "park"]
    assert "task_success lookup 4/4" in run.stdout


def test_the_demo_writes_its_own_cost_report_from_its_request_log(tmp_path):
    import json

    from dataflow.ops.cost import write_cost_report

    lab = (ROOT / "labs" / "18_01_05_stakeholder_demo.py").read_text(encoding="utf-8")
    assert "write_cost_report" in lab and "ops/cost_report.md" not in lab
    assert "cost_of(http_log.name" in lab and "cost_of(cut_log.name" in lab
    rows = [
        {"request_id": f"r-{route}", "route": route, "model": "qwen3:8b", "ms": 900.0, "ticket_chars": 60,
         "tokens": {"input": 1500, "output": 200, "total": 1700}}
        for route in ("lookup", "retrieve", "refund")
    ]
    log = tmp_path / "http.jsonl"
    log.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    text = write_cost_report(log, tmp_path / "demo_cost_report.md")
    assert "rows 3" in text and "No money column" in text and not CURRENCY.search(text)
    minute_five = next(line for line in (ROOT / "career" / "pm" / "demo_script.md").read_text(encoding="utf-8").splitlines()
                       if line.startswith("Minute 5."))
    assert "write_cost_report" in minute_five and "ops/cost_report.md" not in minute_five


def test_the_untaught_leftovers_are_gone():
    # business/ (an offer, a price sheet, a SaaS comparison) and three labs no lecture taught; offer.md stated a
    # service level no run showed.
    assert not (ROOT / "business").is_dir() or not any((ROOT / "business").rglob("*.md"))
    for stem in ("18_01_07_own_the_harness", "18_02_03_portfolio_walkthrough", "18_02_07_saas_replace"):
        for suffix in (".py", ".ipynb"):
            assert not (ROOT / "labs" / (stem + suffix)).exists(), stem + suffix
    assert "business/" not in (ROOT / "README.md").read_text(encoding="utf-8")
    labs = (ROOT / "labs" / "README.md").read_text(encoding="utf-8")
    assert "18_01_07" not in labs and "18_02_03" not in labs and "18_02_07" not in labs
