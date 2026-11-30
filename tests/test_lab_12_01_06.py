"""Lab 12.01.06 (24.12): the critic node typed by the student over the package's pieces; the merge dropped (the
model's misses only) as the break. The scripted model drafts without the role title and finds nothing itself,
so every miss the run shows is the code's."""

import importlib
import re
import runpy
from pathlib import Path

import pytest

import config
from talentflow.graphs.score_resumes import load_resumes
from tests.fixtures.arch_r1 import CRITIC_DRAFTS, DRAFT_NO_ROLE, REVISED, RUBBER_STAMP, ScriptedChat
from tests.fixtures.lab_copy import lab_copy

package = importlib.import_module("talentflow.graphs.critic")  # the package exports a critic function under the same name

LAB = Path(__file__).resolve().parents[1] / "labs" / "12_01_06_critic.py"
MERGE = "    merged = _merge_misses(coded, _items_of(decision))\n"
TABLE = ["the name\tyes\t1\tFalse", "the skill\tyes\t1\tFalse", "the role title\tyes\t1\tFalse"]


@pytest.fixture
def scripted(monkeypatch):
    monkeypatch.delenv("TALENTFLOW_PLANT_EMPTY_CRITIC", raising=False)
    model = ScriptedChat(replies=[DRAFT_NO_ROLE, REVISED], structured=RUBBER_STAMP)
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return model


def _sarah() -> dict:
    loaded = load_resumes()
    row = next(r for r in loaded["resumes"] if r["name"] == "Sarah Chen")
    return {"name": row["name"], "resume": row["text"], "job": loaded["job"]}


def _table(out: list[str]) -> list[str]:
    start = out.index("left_out\tcaught\tmisses\trevision_equals_draft") + 1
    return out[start : start + 3]


def test_lab_code_catches_every_left_out_fact(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model ScriptedChat None"
    assert out[1] == "langchain-core 1.6.2" and out[2] == "langgraph 1.2.11"
    assert "miss_list 1" in out
    assert "   code {'what': 'role title Software Engineer', 'where': 'job file'}" in out
    assert out[out.index("revision") + 1] == REVISED
    assert _table(out) == TABLE
    assert "caught 3 of 3" in out
    assert re.fullmatch(r"bill calls=3 tokens_in=300 tokens_out=30 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 3


def test_typed_critic_matches_the_package(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    finds = {"Misses": {"items": [{"what": "the closing line is vague", "where": "draft"}]}}
    for _, _, draft in CRITIC_DRAFTS:
        state = {**_sarah(), "draft": draft}
        for structured in (RUBBER_STAMP, finds):
            mine = lab["critic"](state, model=ScriptedChat(structured=structured))
            theirs = package.critic(state, model=ScriptedChat(structured=structured))
            assert mine == theirs


def test_break_model_only_catches_nothing(scripted, tmp_path, capsys):
    broken = lab_copy(LAB, tmp_path, MERGE, "    merged = _items_of(decision)\n")
    runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert "miss_list 0" in out
    assert "revision_equals_draft True" in " ".join(out)
    assert _table(out) == ["the name\tno\t0\tTrue", "the skill\tno\t0\tTrue", "the role title\tno\t0\tTrue"]
    assert "caught 0 of 3" in out
