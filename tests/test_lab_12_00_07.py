"""Lab 12.00.07 (24.7): gate, after_gate, tally and after_votes typed by the student; the threshold raised to
three as the break. Scripted reviewers: the money reviewer flags a reply that says refund, the other two never
flag, so T-3005's reply is flagged once and T-3003's not at all."""

import re
import runpy
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

import config
from dataflow.patterns import gate_vote
from tests.fixtures.arch_r1 import NO_ID_REPLY, POLICY_REPLY, RISKY_REPLY, ScriptedChat, text_of
from tests.fixtures.lg_r1 import lab_copy_dataflow

LAB = Path(__file__).resolve().parents[1] / "labs" / "12_00_07_gate_and_vote.py"
T3005 = "You billed me twice for order DF-1010. Please reverse the extra charge."
REVIEWERS = ["review_money", "review_order", "review_policy"]


def money_flags_refunds(messages) -> dict:
    text = text_of(messages)
    if "the money reviewer" in text and "refund" in text.split("Reply:", 1)[-1].lower():
        return {"flag": True, "why": "scripted: the reply promises a refund"}
    return {"flag": False, "why": "scripted: nothing to flag"}


def _model(replies) -> ScriptedChat:
    return ScriptedChat(replies=list(replies), structured={"Vote": money_flags_refunds})


@pytest.fixture
def scripted(monkeypatch):
    model = _model([RISKY_REPLY, POLICY_REPLY])
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return model


def _verdicts(out: list[str]) -> list[str]:
    return [line for line in out if line.startswith("verdict ")]


def test_lab_holds_the_flagged_reply_and_ships_the_clean_one(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model ScriptedChat None"
    assert out[1] == "langchain-core 1.6.2" and out[2] == "langgraph 1.2.11"
    assert _verdicts(out) == ["verdict hold for a person, flagged by money | NEED 1", "verdict ship | NEED 1"]
    assert "gate passed | sent back 0" in out
    assert "step 2 next ['review_money', 'review_order', 'review_policy']" in out
    assert any(line.startswith("vote money flag True seconds ") for line in out)
    assert "one_after_another path review_money > review_order > review_policy" in out
    assert any(line.startswith("T-3005 reviewers in one step ") for line in out)
    assert re.fullmatch(r"bill calls=11 tokens_in=1100 tokens_out=110 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 11  # two runs of four calls, then the three reviewers again in a line


def test_gate_sends_a_reply_without_the_order_id_back_once(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    miss = {"ticket": T3005, "reply": NO_ID_REPLY}
    assert lab["gate"](miss) == {"gate_miss": "the reply does not name DF-1010", "gate_retries": 1}
    assert lab["gate"]({"ticket": T3005, "reply": RISKY_REPLY}) == {"gate_miss": ""}
    assert lab["gate"]({"ticket": "What is your return window?", "reply": POLICY_REPLY}) == {"gate_miss": ""}
    assert lab["after_gate"]({**miss, "gate_miss": "x", "gate_retries": 1}) == "draft_reply"
    assert lab["after_gate"]({**miss, "gate_miss": "x", "gate_retries": 2}) == REVIEWERS
    assert lab["after_gate"]({**miss, "gate_miss": ""}) == REVIEWERS
    graph = gate_vote.build_reply_guard(model=_model([NO_ID_REPLY, RISKY_REPLY]))
    out = graph.invoke({"ticket": T3005})
    assert out["gate_retries"] == 1 and out["gate_miss"] == "" and out["reply"] == RISKY_REPLY


def test_typed_pieces_match_the_package(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    states = [
        {"ticket": T3005, "reply": NO_ID_REPLY},
        {"ticket": T3005, "reply": RISKY_REPLY, "gate_retries": 1},
        {"ticket": "What is your return window?", "reply": POLICY_REPLY},
    ]
    for state in states:
        assert lab["gate"](state) == gate_vote.gate(state)
        after = {**state, **gate_vote.gate(state)}
        assert lab["after_gate"](after) == gate_vote.after_gate(after)
    for flags in ([], [True], [True, False, False], [True, True, False], [True, True, True]):
        votes = [{"reviewer": str(i), "flag": f} for i, f in enumerate(flags)]
        for need in (1, 2, 3):
            assert lab["tally"](votes, need) == gate_vote.tally(votes, need)
    for replies in ([RISKY_REPLY], [NO_ID_REPLY, RISKY_REPLY], [NO_ID_REPLY], [POLICY_REPLY]):
        lab["build_guard"].__globals__["chat"] = _model(replies)  # the lab's nodes read the module's chat
        thread = {"configurable": {"thread_id": "same"}}
        mine = lab["build_guard"]().invoke({"ticket": T3005}, thread)
        package = gate_vote.build_reply_guard(model=_model(replies), need=1).invoke({"ticket": T3005})
        for key in ("reply", "gate_miss", "gate_retries", "verdict"):
            assert mine.get(key) == package.get(key), key


def test_the_three_reviewers_run_in_one_superstep(scripted):
    graph = gate_vote.build_reply_guard(model=_model([RISKY_REPLY]), checkpointer=InMemorySaver())
    thread = {"configurable": {"thread_id": "t"}}
    chunks = [list(chunk) for chunk in graph.stream({"ticket": T3005}, thread, stream_mode="updates")]
    steps = [list(snap.next) for snap in reversed(list(graph.get_state_history(thread)))]
    assert REVIEWERS in steps  # one step whose next holds all three
    # On langgraph 1.2.11 updates mode sends one chunk per finished task: three chunks for that one step.
    assert sorted(name for chunk in chunks for name in chunk if name in REVIEWERS) == REVIEWERS
    assert all(len(chunk) == 1 for chunk in chunks)


def test_a_reviewer_answer_the_code_cannot_read_counts_as_a_flag():
    def money_says_nothing(messages):
        return "" if "the money reviewer" in text_of(messages) else {"flag": False, "why": "scripted: nothing"}

    model = ScriptedChat(replies=[POLICY_REPLY], structured={"Vote": money_says_nothing})
    out = gate_vote.build_reply_guard(model=model).invoke({"ticket": "What is your return window?"})
    money = next(vote for vote in out["votes"] if vote["reviewer"] == "money")
    assert money["flag"] is True
    assert money["why"].startswith("no vote the code could read (") and money["why"].endswith("counts as a flag")
    assert out["verdict"] == "hold for a person, flagged by money"


def test_break_need_three_ships_the_flagged_reply(scripted, tmp_path, capsys):
    broken = lab_copy_dataflow(LAB, tmp_path, "NEED = 1  #", "NEED = 3  #")
    runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert any(line.startswith("vote money flag True ") for line in out)
    assert _verdicts(out) == ["verdict ship | NEED 3", "verdict ship | NEED 3"]
