"""Lab 06.09.01 (25.3): research_policy and the lead typed by the student; the worker's whole history returned as
the break. One scripted model plays the lead and the workers by their prompts (tests/fixtures/arch_r2.py), and a
hashing index stands in for the Section 8 index, here and only here. Every call is 100 tokens in and 10 out."""

import importlib
import re
import runpy
from pathlib import Path

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool

import config
from dataflow.graphs import v7_orchestrator as orch
from dataflow.rag.faiss_index import build_faiss_index
from dataflow.rag.load import WIKI_DIR, load_knowledge_base
from tests.fixtures.arch_r2 import LEAD_ANSWER, QUESTION, SUBQUESTIONS, WORKER_ANSWER, RoleChat, lead_and_workers
from tests.fixtures.hashing_embeddings import HashingEmbeddings
from tests.fixtures.lab_copy import lab_copy

RT = importlib.import_module("dataflow.tools.retrieve")
LAB = Path(__file__).resolve().parents[1] / "labs" / "06_09_01_lead_and_worker_agents.py"
RETURN_LINE = '    return result["messages"][-1].text\n'


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    index_dir = tmp_path / "index"
    RT.set_index(build_faiss_index(docs=load_knowledge_base(roots=(WIKI_DIR,)), index_dir=index_dir, embeddings=HashingEmbeddings()))
    model = RoleChat(by_role=lead_and_workers)
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    yield model
    RT.reset_index()


def _returned_sizes(out: list[str]) -> list[int]:
    return [int(re.search(r"returned (\d+) characters", line).group(1)) for line in out if "returned" in line and "characters:" in line]


def test_lead_splits_three_ways_and_prints_two_bills_and_the_total(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None"
    assert out[1] == "langchain-core 1.6.2" and out[2] == "langgraph 1.2.11"
    assert "lead call 1 tokens_in 100 tokens_out 10 | sub-questions sent 3" in out
    assert "lead call 2 tokens_in 100 tokens_out 10 | sub-questions sent 0" in out
    assert "lead called research_policy 3 times" in out
    workers = [line for line in out if line.startswith("worker ")]
    assert len(workers) == 3
    for n, line in enumerate(workers, 1):
        assert re.fullmatch(rf"worker {n} \| calls 2 tokens_in 200 tokens_out 20 seconds \d+\.\d", line)
    assert sorted(line.split("asked: ", 1)[1] for line in out if line.startswith("   asked: ")) == sorted(SUBQUESTIONS)
    assert _returned_sizes(out) == [len(WORKER_ANSWER)] * 3
    assert "lead state human ai tool tool tool ai" in out
    assert "retrieve messages in the lead's state 0" in out
    assert "answer " + LEAD_ANSWER in out
    assert re.fullmatch(r"lead bill calls=2 tokens_in=200 tokens_out=20 seconds=\d+\.\d", out[-3])
    assert re.fullmatch(r"workers bill calls=6 tokens_in=600 tokens_out=60 seconds=\d+\.\d", out[-2])
    assert re.fullmatch(r"bill calls=8 tokens_in=800 tokens_out=80 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 8


def test_typed_tool_and_lead_match_the_package(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    worker = orch.build_worker(RoleChat(by_role=lead_and_workers))
    package_tool = orch.make_research_policy(worker)
    mine_wire, package_wire = convert_to_openai_tool(lab["research_policy"]), convert_to_openai_tool(package_tool)
    for wire in (mine_wire, package_wire):  # the package's copy sits one level deeper, so its docstring is indented more
        wire["function"]["description"] = " ".join(wire["function"]["description"].split())
    assert mine_wire == package_wire
    mine = lab["research_policy"].invoke({"question": SUBQUESTIONS[0]})
    assert isinstance(mine, str) and mine == package_tool.invoke({"question": SUBQUESTIONS[0]}) == WORKER_ANSWER
    package_lead = orch.build_policy_lead(model=RoleChat(by_role=lead_and_workers))
    ask = {"messages": [{"role": "user", "content": QUESTION}]}
    lab_out, package_out = lab["lead"].invoke(ask), package_lead.invoke(ask)
    assert [m.type for m in lab_out["messages"]] == [m.type for m in package_out["messages"]]
    assert lab_out["messages"][-1].content == package_out["messages"][-1].content == LEAD_ANSWER
    assert all(m.name == "research_policy" for m in package_out["messages"] if m.type == "tool")


def test_worker_messages_never_enter_the_leads_state(scripted, capsys):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    state = lab["total"]["state"]
    tool_messages = [m for m in state["messages"] if m.type == "tool"]
    assert len(tool_messages) == 3
    for message in tool_messages:
        assert message.name == "research_policy"
        assert message.content == WORKER_ANSWER  # one string, the worker's last message only
        assert "retrieve" not in message.content and "tool_calls" not in message.content


def test_break_returns_the_whole_history_and_the_tool_message_grows(scripted, tmp_path, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    good = _returned_sizes(capsys.readouterr().out.splitlines())
    broken = lab_copy(LAB, tmp_path, RETURN_LINE, '    return str(result["messages"])\n')
    lab = runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    bad = _returned_sizes(out)
    assert len(bad) == 3 and min(bad) >= 5 * max(good)
    for message in (m for m in lab["total"]["state"]["messages"] if m.type == "tool"):
        assert "HumanMessage" in message.content and "'name': 'retrieve'" in message.content
        assert "ToolMessage" in message.content and WORKER_ANSWER in message.content
