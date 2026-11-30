"""Lab 06.11.02 (26.2): the deep agent's build and the stream loop typed by the student; the to-do middleware
deleted as the break. One scripted model plays the agent and its reader (tests/fixtures/arch_r3.py): plan, task,
plan done, report. Every call is 100 tokens in and 10 out."""

import re
import runpy
from pathlib import Path

import pytest

import config
from research_agent.agent import build_research_agent, files_from_state
from tests.fixtures.arch_r3 import PLAN, PLAN_DONE, READER_ANSWER, REPORT_PATH, TASK_DESCRIPTION, research_model
from tests.fixtures.lab_copy import lab_copy

LAB = Path(__file__).resolve().parents[1] / "labs" / "06_11_02_create_deep_agent.py"
MIDDLEWARE_LINE = "        middleware=[TodoListMiddleware()],\n"


@pytest.fixture
def scripted(monkeypatch):
    model = research_model()
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return model


def _todo_line(items):
    return "todos " + " | ".join(f"{item['status']}: {item['content']}" for item in items)


def test_tools_in_order_the_plan_the_task_and_the_bill(scripted, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None"
    assert out[1:4] == ["langchain-core 1.6.2", "langgraph 1.2.11", "deepagents 0.7.13"]
    assert out[4] == "reader spec | name reader | tools ['read_document']"
    tools = [line.split()[1] for line in out if line.startswith("tool ")]
    assert tools == ["write_todos", "task", "write_todos", "write_file"]  # the lead's calls; the reader's read is inside task
    assert [line for line in out if line.startswith("todos ")] == [_todo_line(PLAN), _todo_line(PLAN_DONE)]
    assert "task called: yes" in out
    assert "   task sent to reader : " + TASK_DESCRIPTION in out
    assert f"   task got back {len(READER_ANSWER)} characters: {READER_ANSWER}" in out
    assert "state has a todos key: True" in out
    assert f"virtual files ['{REPORT_PATH}']" in out
    assert "report " + REPORT_PATH in out
    # the agent's five calls and the reader's two, all seen by the counter on the stream
    assert re.fullmatch(r"bill calls=7 tokens_in=700 tokens_out=70 seconds=\d+\.\d", out[-1])
    assert scripted.calls == 7


def test_typed_build_matches_the_package(scripted):
    lab = runpy.run_path(str(LAB), run_name="__main__")
    mine, package = lab["build_agent"](research_model()), build_research_agent(model=research_model())
    assert sorted(mine.get_graph().nodes) == sorted(package.get_graph().nodes)
    ask = {"messages": [{"role": "user", "content": "returns"}]}
    a, b = mine.invoke(ask, {"recursion_limit": 40}), package.invoke(ask, {"recursion_limit": 40})
    assert [m.type for m in a["messages"]] == [m.type for m in b["messages"]]
    assert [getattr(m, "name", None) for m in a["messages"]] == [getattr(m, "name", None) for m in b["messages"]]
    assert a["todos"] == b["todos"] == PLAN_DONE
    assert sorted(files_from_state(a)) == sorted(files_from_state(b)) == [REPORT_PATH]


def test_break_no_middleware_no_write_todos_and_no_todos_key(scripted, tmp_path, capsys):
    broken = lab_copy(LAB, tmp_path, MIDDLEWARE_LINE, "")
    lab = runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert not [line for line in out if line.startswith("todos ")]
    assert "state has a todos key: False" in out
    assert "todos" not in lab["state"]
    errors = [m for m in lab["state"]["messages"] if m.type == "tool" and m.name == "write_todos"]
    assert errors and all(m.status == "error" and "is not a valid tool" in m.content for m in errors)
