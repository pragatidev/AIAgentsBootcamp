"""Every Part 7 lab reads a model's text the same way on every provider (ARCH-R5, ruling V3.1-z16).

On langchain-google-genai 4.4.0 a reply's .content is a list of content blocks, where on Ollama it is a string
(LAB_FIX_RESULT.md, HOSTED CAPTURES, points 1 and 2). Each lab runs here exactly as its own test runs it (that
test's fixture: the same script, paths and stand-ins), with one change: the model .env would give is a BlockChat
(tests/fixtures/arch_r5.py), which plays the same script but returns every reply's text as content blocks. Each
lab must run to its last line, the bill, and no reply may reach the screen as a raw block list. Where a lab passes
a model's text on (a tool's return, a desk's reply), that text must be a plain string.
"""

import runpy
from pathlib import Path

import pytest

import config
from dataflow.graphs import v7_orchestrator as orch
from tests.fixtures.arch_r2 import LEAD_ANSWER, QUESTION, SUBQUESTIONS, WORKER_ANSWER, lead_and_workers
from tests.fixtures.arch_r5 import BlockChat, like
from tests.test_lab_06_09_01 import scripted as lab_25_3
from tests.test_lab_06_09_02 import scripted as lab_25_5
from tests.test_lab_06_09_03 import scripted as lab_25_6
from tests.test_lab_06_09_05 import scripted as lab_25_8
from tests.test_lab_06_09_06 import scripted as lab_25_9
from tests.test_lab_06_11_02 import scripted as lab_26_2
from tests.test_lab_06_11_03 import scripted as lab_26_3
from tests.test_lab_06_11_05 import scripted as lab_26_4
from tests.test_lab_06_12_02 import scripted as lab_27_2
from tests.test_lab_06_12_04 import scripted as lab_27_4
from tests.test_lab_06_12_06 import scripted as lab_27_5
from tests.test_lab_12_00_03 import scripted as lab_24_3
from tests.test_lab_12_00_07 import scripted as lab_24_7
from tests.test_lab_12_01_04 import scripted as lab_24_10
from tests.test_lab_12_01_06 import scripted as lab_24_12
from tests.test_lab_12_02_02 import scripted as lab_24_14

LABS = Path(__file__).resolve().parents[1] / "labs"
RAW_BLOCKS = ("{'type': 'text'", '{"type": "text"', "[{'type'")

PART_7 = [
    ("lab_24_3", "12_00_03_three_shapes_and_the_bill.py"),
    ("lab_24_7", "12_00_07_gate_and_vote.py"),
    ("lab_24_10", "12_01_04_plan_execute.py"),
    ("lab_24_12", "12_01_06_critic.py"),
    ("lab_24_14", "12_02_02_eval_optimize.py"),
    ("lab_25_3", "06_09_01_lead_and_worker_agents.py"),
    ("lab_25_5", "06_09_02_build_a_supervisor.py"),
    ("lab_25_6", "06_09_03_debug_a_failed_handoff.py"),
    ("lab_25_8", "06_09_05_handoffs_with_command.py"),
    ("lab_25_9", "06_09_06_overspawn_and_the_cap.py"),
    ("lab_26_2", "06_11_02_create_deep_agent.py"),
    ("lab_26_3", "06_11_03_filesystem_and_todo.py"),
    ("lab_26_4", "06_11_05_portfolio_research_agent.py"),
    ("lab_27_2", "06_12_02_wake_on_ticket_file.py"),
    ("lab_27_4", "06_12_04_inbox_resolve.py"),
    ("lab_27_5", "06_12_06_nightly_triage.py"),
]


def run_on_blocks(request, monkeypatch, fixture: str, lab: str) -> tuple[dict, list[str], BlockChat]:
    """The lab's own test fixture, then its model swapped for a BlockChat playing the same script."""
    given = request.getfixturevalue(fixture)  # the model, or (a folder, the model) in Sections 26 and 27
    block = like(given[-1] if isinstance(given, tuple) else given)
    monkeypatch.setattr(config, "get_chat_model", lambda **k: block)
    capsys = request.getfixturevalue("capsys")
    namespace = runpy.run_path(str(LABS / lab), run_name="__main__")
    return namespace, capsys.readouterr().out.splitlines(), block


@pytest.mark.parametrize("fixture, lab", PART_7, ids=[f for f, _ in PART_7])
def test_every_part7_lab_runs_to_its_bill_with_no_block_list_on_screen(request, monkeypatch, fixture, lab):
    _, out, block = run_on_blocks(request, monkeypatch, fixture, lab)
    assert out[0] == "model BlockChat None"
    assert block.calls > 0
    on_screen = [line for line in out if any(raw in line for raw in RAW_BLOCKS)]
    assert on_screen == []
    assert out[-1].startswith("bill calls=")


def test_lead_and_worker_text_stays_a_string(request, monkeypatch):
    lab, out, _ = run_on_blocks(request, monkeypatch, "lab_25_3", "06_09_01_lead_and_worker_agents.py")
    returned = [m.content for m in lab["total"]["state"]["messages"] if m.type == "tool"]
    assert len(returned) == 3 and all(type(text) is str and text == WORKER_ANSWER for text in returned)
    assert "answer " + LEAD_ANSWER in out
    mine = lab["research_policy"].invoke({"question": SUBQUESTIONS[0]})
    package = orch.make_research_policy(orch.build_worker(BlockChat(by_role=lead_and_workers)))
    theirs = package.invoke({"question": SUBQUESTIONS[0]})
    assert isinstance(mine, str) and isinstance(theirs, str) and mine == theirs == WORKER_ANSWER
    answer = orch.build_policy_lead(model=BlockChat(by_role=lead_and_workers)).invoke(
        {"messages": [{"role": "user", "content": QUESTION}]}
    )["messages"][-1]
    assert answer.text == LEAD_ANSWER


def test_both_desks_replies_are_plain_sentences(request, monkeypatch):
    lab, _, _ = run_on_blocks(request, monkeypatch, "lab_25_9", "06_09_06_overspawn_and_the_cap.py")
    team, one = lab["table"]
    assert team["reply"] == "We reversed the extra charge on DF-1010. Sorry for the duplicate bill."
    assert one["reply"] == "Order DF-1010 was billed twice; the extra 22.0 is refunded."


def test_the_handoff_desks_last_word_is_a_sentence(request, monkeypatch):
    _, out, _ = run_on_blocks(request, monkeypatch, "lab_25_8", "06_09_05_handoffs_with_command.py")
    assert "reply ai: Your refund of 22.0 on DF-1010 is approved and written. It will show on your statement." in out
