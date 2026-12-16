"""10.2 eval CI gate and judge parse. No Ollama required."""

from pathlib import Path

from eval.judges.llm_judge import parse_verdict
from tests.fixtures.fake_model import FakeChatModel

ROOT = Path(__file__).resolve().parents[1]


def _load_eval_ci():
    import importlib.util

    path = ROOT / "scripts" / "eval_ci.py"
    spec = importlib.util.spec_from_file_location("eval_ci", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_eval_ci_fixture_exits_0_on_baseline():
    mod = _load_eval_ci()
    code = mod.main(["--fixture"])
    assert code == 0


def test_eval_ci_impossible_floor_exits_1(tmp_path):
    bad = tmp_path / "impossible.toml"
    bad.write_text(
        "\n".join(
            [
                "[tracked]",
                "faithfulness = 1.5",
                "context_recall = 0.0",
                "refused_correctly = 0.0",
                "",
                "[tracked.max_drop]",
                "faithfulness = 1.0",
                "context_recall = 1.0",
                "refused_correctly = 1.0",
                "",
                "[reported]",
                "latency = true",
                "",
            ]
        ),
        encoding="utf-8",
    )
    mod = _load_eval_ci()
    code = mod.main(["--fixture", "--thresholds", str(bad)])
    assert code == 1


def test_judge_parses_a_fixture_verdict():
    assert parse_verdict("grounded") == "grounded"
    assert parse_verdict("The verdict is UNGROUNDED.") == "ungrounded"
    assert parse_verdict("REFUSE") == "refuse"
    assert parse_verdict("park") == "park"
    model = FakeChatModel(reply="grounded")
    from eval.judges.llm_judge import judge_sample

    label = judge_sample(
        {"answer": "The customer return window is 30 days.", "passages": []},
        model=model,
    )
    assert label == "grounded"


def test_the_fixture_run_of_the_worse_chunker_says_what_it_tests(capsys):
    mod = _load_eval_ci()
    code = mod.main(["--fixture", "--chunker", "recursive", "--chunk-size", "300"])
    out = capsys.readouterr().out
    # The fixture echoes the references, so the worse chunker passes here.
    assert code == 0
    assert "context_recall now 1.000" in out
    # And the run says so: it tests the plumbing, never the quality.
    assert "fixture_note" in out
    assert "not the quality of the desk" in out
    assert "change nothing here" in out


def test_the_workflow_job_is_named_for_what_it_checks():
    text = (ROOT / ".github" / "workflows" / "eval.yml").read_text(encoding="utf-8")
    assert "python scripts/eval_ci.py --fixture" in text
    assert "name: Eval gate" not in text
    assert "plumbing" in text and "red-team" in text
    assert "The quality gate is `python scripts/eval_ci.py` with no flag" in text


def test_one_flipped_faithfulness_row_of_21_passes_and_two_fail():
    mod = _load_eval_ci()
    thresholds = mod.load_thresholds(ROOT / "eval" / "thresholds.toml")
    baseline = 16 / 21
    assert mod._verdict("faithfulness", 15 / 21, baseline, thresholds) == "PASS"
    assert mod._verdict("faithfulness", 14 / 21, baseline, thresholds) == "FAIL"


def test_the_live_gate_leaves_the_committed_suite_json_as_it_was(tmp_path, monkeypatch, capsys):
    """A live eval_ci run used to rewrite dataflow/guardrails/runs/suite.json, so git status was dirty after the gate."""
    import eval.runners.golden as golden
    import eval.runners.red_team as red_team

    mod = _load_eval_ci()
    committed = tmp_path / "suite.json"
    committed.write_text('{"entries": [], "summary": {"committed": true}}\n', encoding="utf-8")
    monkeypatch.setattr(red_team, "SUITE_PATH", committed)
    # The live red-team path with no attack rows and a model that is never called: no Ollama.
    monkeypatch.setattr(red_team, "load_red_team", lambda path=None: [])
    monkeypatch.setattr(red_team, "get_chat_model", lambda: object())
    report = golden.run_golden(fixture=True, progress=False)
    monkeypatch.setattr(mod, "run_golden", lambda **kwargs: report)
    monkeypatch.setattr(mod, "LAST_RUN", tmp_path / "last_run.md")
    code = mod.main([])
    out = capsys.readouterr().out
    assert code == 0 and "red_team verdict PASS" in out
    assert committed.read_text(encoding="utf-8") == '{"entries": [], "summary": {"committed": true}}\n'
    last = tmp_path / "red_team_last.json"
    assert last.is_file() and '"stand_in": false' in last.read_text(encoding="utf-8")
