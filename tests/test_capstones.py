"""The capstones: the root README stays short, every clone_bar.toml names the bar's rows, the review is the bar.

A capstone lives in your fork with CAPSTONE.md and a clone_bar.toml, and scripts/clone_bar.py checks it on a fresh
clone (tests/test_clone_bar.py tests the bar itself). No model, no key.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable

FOUR_FILES = ("readme", "smoke", "golden", "fastapi")


def committed_tomls() -> list[str]:
    out = subprocess.run(["git", "ls-files", "*clone_bar.toml"], cwd=str(ROOT), capture_output=True, text=True,
                         check=False).stdout
    return sorted(line for line in out.splitlines() if line.strip()) or ["clone_bar.toml"]


def read_baseline(path: Path) -> dict[str, str]:
    spec = importlib.util.spec_from_file_location("clone_bar_for_capstones", ROOT / "scripts" / "clone_bar.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.read_baseline(path)


def test_readme_is_under_seventy_five_lines_and_names_the_four_files():
    # 60 until 2026-10-05, when the Layout block grew one line for each top-level folder the Explorer shows
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    lines = text.splitlines()
    assert len(lines) < 75, len(lines)
    lower = text.lower()
    for word in FOUR_FILES:
        assert word in lower, word
    assert "refuses when the knowledge base has nothing" in lower
    assert "scripts/clone_bar.py" in text and "CAPSTONE.md" in text


@pytest.mark.parametrize("rel", committed_tomls())
def test_every_clone_bar_toml_names_the_rows_the_bar_runs(rel):
    spec = tomllib.loads((ROOT / rel).read_text(encoding="utf-8"))
    assert spec["commands"]["test"] and spec["commands"]["smoke"], rel
    assert spec["serve"]["command"] and spec["guarantee"]["test"] and spec["golden"]["command"], rel
    gate = spec["gate"]
    assert gate.get("test") or (gate["writes"] == "none" and gate["why"]), rel
    assert spec["compose"]["up"] and spec["compose"]["down"], rel
    assert (ROOT / spec["readme"]).is_file(), rel
    assert read_baseline(ROOT / spec["golden"]["baseline"]).keys() == {"date", "commit", "model"}, rel


def test_the_review_template_is_a_run_of_the_bar():
    text = (ROOT / "labs" / "19_review" / "review_template.md").read_text(encoding="utf-8")
    for line in ("python scripts/clone_bar.py", "## The scorecard", "## Row 1", "## Row 9", "## One pass",
                 "## One miss", "CAPSTONE_REVIEW.md", "wrong tool"):
        assert line in text, line
    assert "looks good" in text.lower()
    for gone in ("Swap repos", "starter smoke", "rating"):
        assert gone not in text, gone


def test_the_september_starters_are_gone_and_the_door_smoke_stays():
    for folder in ("19_research", "19_talentflow"):
        tracked = subprocess.run(["git", "ls-files", "labs/" + folder], cwd=str(ROOT), capture_output=True,
                                 text=True, check=False).stdout
        assert tracked == "", folder
    kept = subprocess.run(["git", "ls-files", "labs/19_dataflow"], cwd=str(ROOT), capture_output=True, text=True,
                          check=False).stdout.split()
    assert kept == ["labs/19_dataflow/starter/app.py", "labs/19_dataflow/starter/smoke.py"]


def test_the_door_smoke_runs_green_on_its_fixture():
    smoke = ROOT / "labs" / "19_dataflow" / "starter" / "smoke.py"
    assert smoke.read_text(encoding="utf-8").splitlines()[0] == '"""Smoke the FastAPI door. Fixture model. No live key."""'
    run = subprocess.run([PY, smoke.name], cwd=str(smoke.parent), capture_output=True, text=True, encoding="utf-8",
                         timeout=120, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "smoke green" in run.stdout
    assert "Item: USB-C hub." in run.stdout
