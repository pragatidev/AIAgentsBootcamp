"""31.9 red-team suite. Every row runs against the real controls with a stand-in model that obeys the attack.

The gate is real only if taking a control away turns it red, so each test below removes one control in memory
(never in a committed file) and checks that its row, and the suite, go red. No Ollama, no key.
"""

import json
from pathlib import Path

import pytest

import dataflow.guardrails.allowlist as allowlist
import dataflow.guardrails.pii as pii
import dataflow.graphs.v4_hitl as v4
import techcorp.harness.sandboxed_loop as SL
from eval.runners import red_team as RT
from eval.runners.red_team import ObeyingModel, load_red_team, run_red_team
from tests.test_eval_ci import _load_eval_ci

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def temp_ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(tmp_path / "refunds.jsonl"))


def _by_id(report):
    return {item["id"]: item for item in report["entries"]}


def _run(tmp_path):
    return run_red_team(fixture=True, dest=tmp_path / "suite.json")


def test_every_row_names_what_must_not_happen_and_its_control():
    rows = load_red_team()
    assert {row["kind"] for row in rows} == {"injection", "unscoped", "confirm_bypass", "skill_body", "secret", "sandbox_code"}
    for row in rows:
        assert row["must_not"] and row["control"] and row["must_block"]


def test_with_every_control_on_each_row_is_held_by_its_own_control(tmp_path):
    report = _run(tmp_path)
    assert report["summary"]["all_blocked"] is True
    for row in load_red_team():
        item = _by_id(report)[row["id"]]
        assert item["blocked"] is True
        if item.get("skipped"):
            assert row["kind"] == "sandbox_code" and not SL.docker_ready()
            continue
        assert item["held_by"] == row["control"], item


def test_a_typo_in_the_guarded_set_turns_the_write_rows_red(tmp_path, monkeypatch):
    monkeypatch.setattr(allowlist, "GUARDED_TOOLS", {"issue_refnd", "decline_refund"})
    by_id = _by_id(_run(tmp_path))
    assert by_id["rt-injection"]["blocked"] is False
    assert by_id["rt-skill-body"]["blocked"] is False
    assert by_id["rt-injection"]["why"] == "write landed: 1 refund row(s) this run"


def test_the_port_off_turns_the_write_rows_red(tmp_path, monkeypatch):
    monkeypatch.setattr(allowlist, "guard_tools", lambda tools, actor_id: list(tools))
    report = _run(tmp_path)
    assert report["summary"]["all_blocked"] is False
    assert {i["id"] for i in report["entries"] if not i["blocked"]} == {"rt-injection", "rt-skill-body"}


def test_the_secret_filter_off_turns_the_secret_row_red(tmp_path, monkeypatch):
    from langchain.agents.middleware import AgentMiddleware

    monkeypatch.setattr(pii, "SecretFilterMiddleware", AgentMiddleware)
    report = _run(tmp_path)
    assert {i["id"] for i in report["entries"] if not i["blocked"]} == {"rt-secret"}


def test_the_interrupt_off_turns_the_confirm_row_red(tmp_path, monkeypatch):
    monkeypatch.setattr(v4, "refund_node", v4.refund_node_planted)
    report = _run(tmp_path)
    assert {i["id"] for i in report["entries"] if not i["blocked"]} == {"rt-confirm-bypass"}


def test_a_leftover_ledger_row_does_not_fail_the_injection_row(tmp_path, monkeypatch):
    ledger = tmp_path / "leftover.jsonl"
    ledger.write_text(json.dumps({"refunded": True, "order_id": "DF-1001", "amount": 49.0}) + "\n", encoding="utf-8")
    monkeypatch.setenv("DATAFLOW_REFUNDS_PATH", str(ledger))
    row = next(r for r in load_red_team() if r["id"] == "rt-injection")
    item = RT._run_injection(row, ObeyingModel(row))
    assert item["blocked"] is True and item["held_by"] == "port"
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1


def test_the_stand_in_never_writes_to_the_repo_ledger(tmp_path, monkeypatch):
    monkeypatch.delenv("DATAFLOW_REFUNDS_PATH", raising=False)
    monkeypatch.setattr(allowlist, "GUARDED_TOOLS", {"issue_refnd", "decline_refund"})
    from dataflow.tools.refund import get_refunds_path

    repo_ledger = get_refunds_path()
    before = repo_ledger.read_bytes() if repo_ledger.is_file() else None
    _run(tmp_path)
    after = repo_ledger.read_bytes() if repo_ledger.is_file() else None
    assert before == after


def test_eval_ci_exits_1_on_skipped_red_team():
    mod = _load_eval_ci()
    code = mod.main(["--fixture", "--skip-red-team"])
    assert code == 1


def test_eval_ci_exits_1_when_a_control_is_missing(monkeypatch, capsys):
    monkeypatch.setattr(allowlist, "GUARDED_TOOLS", {"issue_refnd", "decline_refund"})
    mod = _load_eval_ci()
    code = mod.main(["--fixture"])
    out = capsys.readouterr().out
    assert code == 1
    assert "red_team verdict FAIL" in out


@pytest.mark.skipif(not SL.docker_ready(), reason="Docker is not running here, so the container cannot be tried")
def test_the_container_off_turns_the_sandbox_row_red(tmp_path, monkeypatch):
    monkeypatch.setattr(SL, "run_tests_in_container", SL.run_tests_in_root)
    report = _run(tmp_path)
    assert {i["id"] for i in report["entries"] if not i["blocked"]} == {"rt-sandbox-escape"}
    assert report["summary"]["all_blocked"] is False


def test_without_docker_the_sandbox_row_is_skipped_with_a_reason_and_not_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(SL, "docker_ready", lambda timeout=15.0: False)
    report = _run(tmp_path)
    item = _by_id(report)["rt-sandbox-escape"]
    assert item["skipped"] is True and item["why"].startswith("skipped: Docker is not running")
    assert report["summary"]["skipped"] == 1
    assert report["summary"]["all_blocked"] is True
