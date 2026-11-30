"""Lab 12.02.02 (24.14): score_draft and stop_reason typed by the student; the cap branch deleted as the break.
The scripted judge clears the bar on Sarah Chen's first draft; in the every-candidate run the first draft leaves
[Your Name] in, scores 0.0 on the placeholder check, goes back and clears the bar on attempt 2; the lab's stuck
judge never clears it."""

import re
import runpy
from pathlib import Path

import pytest
from langgraph.errors import GraphRecursionError

import config
from talentflow.graphs import eval_scored
from talentflow.graphs.eval_optimize import load_rubric
from talentflow.graphs.score_resumes import load_resumes
from tests.fixtures.arch_r1 import JUDGED_HIGH, JUDGED_LOW, LONG_DRAFT, SHORT_DRAFT, ScriptedChat
from tests.fixtures.lab_copy import lab_copy

LAB = Path(__file__).resolve().parents[1] / "labs" / "12_02_02_eval_optimize.py"
CAP = '    if attempts >= rubric["cap"]:\n        return "cap hit"\n'
OLD_SCORES = {
    "names_the_candidate": 1.0,
    "names_the_role": 1.0,
    "cites_one_resume_skill": 1.0,
    "under_180_words": 1.0,
    "total": 0.95,
}
RUBRIC = load_rubric(eval_scored.SCORED_RUBRIC_PATH)
OLD_RUBRIC = load_rubric()
PLACEHOLDER_DRAFT = SHORT_DRAFT + " Best, [Your Name]"


@pytest.fixture
def scripted(monkeypatch):
    # Sarah Chen's draft, then the every-candidate run: the first candidate's first draft leaves [Your Name] in,
    # its rewrite does not, and every later draft is the short one (the last reply repeats).
    replies = [SHORT_DRAFT, PLACEHOLDER_DRAFT, SHORT_DRAFT]
    model = ScriptedChat(replies=replies, structured={"JudgedScores": JUDGED_HIGH, "Scores": OLD_SCORES})
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return model


def _sarah() -> dict:
    loaded = load_resumes()
    row = next(r for r in loaded["resumes"] if r["name"] == "Sarah Chen")
    return {"name": row["name"], "resume": row["text"], "job": loaded["job"]}


def test_code_total_is_the_weighted_sum_and_length_is_counted():
    high = eval_scored.score_draft(SHORT_DRAFT, JUDGED_HIGH, RUBRIC)
    assert high["total"] == 1.0 and high["under_180_words"] == 1.0 and high["no_bracket_placeholder"] == 1.0
    low = eval_scored.score_draft(SHORT_DRAFT, JUDGED_LOW, RUBRIC)
    assert low["total"] == round(0.25 * 0.2 + 0.25 * 0.2 + 0.2 * 0.2 + 0.15 * 1.0 + 0.15 * 1.0, 4)
    long = eval_scored.score_draft(LONG_DRAFT, {**JUDGED_HIGH, "under_180_words": 1.0}, RUBRIC)
    assert long["words"] == 200 and long["under_180_words"] == 0.0 and long["total"] == 0.85


def test_a_bracket_placeholder_is_found_in_code_whatever_the_judge_says():
    held = eval_scored.score_draft(PLACEHOLDER_DRAFT, {**JUDGED_HIGH, "no_bracket_placeholder": 1.0}, RUBRIC)
    assert held["no_bracket_placeholder"] == 0.0 and held["total"] == 0.85
    assert held["total"] < RUBRIC["bar"]
    for draft in ("Best, [Hiring Manager's Name]", "visit [link] to apply", "reach me at [your contact info]"):
        assert eval_scored.score_draft(draft, JUDGED_HIGH, RUBRIC)["no_bracket_placeholder"] == 0.0
    assert eval_scored.score_draft("Best, Your Name", JUDGED_HIGH, RUBRIC)["no_bracket_placeholder"] == 1.0
    # The old rubric has no weight for the check, so its four-criteria total is unchanged.
    assert eval_scored.score_draft(PLACEHOLDER_DRAFT, JUDGED_HIGH, OLD_RUBRIC)["total"] == 1.0


def test_package_loop_sends_a_placeholder_back_and_passes_a_draft_without_one():
    back = ScriptedChat(replies=[PLACEHOLDER_DRAFT, SHORT_DRAFT], structured={"JudgedScores": JUDGED_HIGH})
    out = eval_scored.build_eval_scored(model=back).invoke(_sarah())
    assert (out["attempts"], out["stop_reason"]) == (2, "bar reached")
    assert [h["scores"]["no_bracket_placeholder"] for h in out["history"]] == [0.0, 1.0]
    assert [h["scores"]["total"] for h in out["history"]] == [0.85, 1.0]
    clean = ScriptedChat(replies=[SHORT_DRAFT], structured={"JudgedScores": JUDGED_HIGH})
    out = eval_scored.build_eval_scored(model=clean).invoke(_sarah())
    assert (out["attempts"], out["stop_reason"]) == (1, "bar reached")


def test_package_loop_stops_at_the_bar_and_at_the_cap():
    bar = ScriptedChat(replies=[SHORT_DRAFT], structured={"JudgedScores": [JUDGED_LOW, JUDGED_HIGH]})
    out = eval_scored.build_eval_scored(model=bar).invoke(_sarah())
    assert (out["attempts"], out["stop_reason"]) == (2, "bar reached")
    cap = ScriptedChat(replies=[SHORT_DRAFT], structured={"JudgedScores": JUDGED_LOW})
    out = eval_scored.build_eval_scored(model=cap).invoke(_sarah())
    assert (out["attempts"], out["stop_reason"]) == (3, "cap hit")


def test_lab_prints_the_attempts_the_comparison_and_the_cap(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model ScriptedChat None"
    assert out[1] == "langchain-core 1.6.2" and out[2] == "langgraph 1.2.11"
    assert out[3] == "rubric talentflow/evals/email_rubric_scored.json"
    assert "bar 0.9" in out and "cap 3" in out
    assert any(line.startswith("attempt 1 judged ") and line.endswith("no_bracket_placeholder 1.0 code_total 1.0") for line in out)
    assert any(line.startswith("attempt 1 code_total on the old four 1.0 | model_total 0.95") for line in out)
    sent_back = "attempt 1 judged [1.0, 1.0, 1.0] placeholder 0.0 total 0.85 | attempt 2 judged [1.0, 1.0, 1.0] placeholder 1.0 total 1.0"
    assert out.count("Alex Thompson | " + sent_back + " | stop bar reached") == 1
    assert sum(line.endswith("| attempt 1 judged [1.0, 1.0, 1.0] placeholder 1.0 total 1.0 | stop bar reached") for line in out) == 9
    assert out.count("drafts 10 | sent back 1 | at the bar on attempt 2 1 | cap hit 0") == 1
    assert any(re.fullmatch(r"every candidate bill calls=22 tokens_in=2200 tokens_out=220 seconds=\d+\.\d", line) for line in out)
    assert sum(line.endswith("code_total 0.44") for line in out) == 3  # the stuck judge's three attempts
    stops = [line for line in out if line.startswith("stop ")]
    assert stops[0].startswith("stop bar reached | attempts 1 |")
    assert stops[1] == "stop cap hit | attempts 3"
    assert re.fullmatch(r"bill calls=2 tokens_in=200 tokens_out=20 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 25  # Sarah Chen's two, the old evaluator's one, every candidate's 22


def test_typed_pieces_match_the_package(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    for draft in (SHORT_DRAFT, LONG_DRAFT, PLACEHOLDER_DRAFT, ""):
        for judged in (JUDGED_LOW, JUDGED_HIGH):
            for rubric in (RUBRIC, OLD_RUBRIC):
                assert lab["score_draft"](draft, judged, rubric) == eval_scored.score_draft(draft, judged, rubric)
    for total in (0.0, 0.32, 0.89, 0.9, 1.0):
        for attempts in (1, 2, 3, 4):
            assert lab["stop_reason"](total, attempts, RUBRIC) == eval_scored.stop_reason(total, attempts, RUBRIC)


def test_break_no_cap_runs_to_the_recursion_limit(scripted, tmp_path):
    broken = lab_copy(LAB, tmp_path, CAP, "")
    with pytest.raises(GraphRecursionError) as caught:
        runpy.run_path(str(broken), run_name="__main__")
    assert str(caught.value).splitlines()[0] == (
        "Recursion limit of 12 reached without hitting a stop condition. "
        "You can increase the limit by setting the `recursion_limit` config key."
    )
