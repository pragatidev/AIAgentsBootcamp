"""Lab 06.11.03 (26.3): a real folder, a person in front of every write, and the approve loop typed by the student;
the backend rooted at the reports folder as the break. The research_agent folder is moved to tmp_path, so nothing
is written into the repo. One scripted model plays the agent and its reader (tests/fixtures/arch_r3.py)."""

import re
import runpy
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

import config
from research_agent import agent as agent_mod
from tests.fixtures.arch_r3 import PLAN, PLAN_DONE, REPORT, REPORT_PATH, research_model
from tests.fixtures.lab_copy import lab_copy

LAB = Path(__file__).resolve().parents[1] / "labs" / "06_11_03_filesystem_and_todo.py"
ROOT_LINE = "backend = make_real_backend(ROOT)\n"


@pytest.fixture
def scripted(tmp_path, monkeypatch):
    folder = tmp_path / "research_agent"
    monkeypatch.setattr(agent_mod, "PACKAGE_DIR", folder)
    model = research_model()
    monkeypatch.setattr(config, "get_chat_model", lambda **k: model)
    return folder, model


def _todo_line(items):
    return "todos " + " | ".join(f"{item['status']}: {item['content']}" for item in items)


def test_the_write_parks_is_approved_and_lands_under_reports(scripted, capsys):
    folder, model = scripted
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "model RoleChat None" and out[3] == "deepagents 0.7.13"
    assert "backend root " + folder.resolve().as_posix() in out
    assert [line for line in out if line.startswith("todos ")] == [_todo_line(PLAN), _todo_line(PLAN_DONE)]
    assert [line for line in out if line.startswith("parked ")] == ["parked write_file " + REPORT_PATH + " | approved"]
    assert "   reports/return_complaints.md" in out
    assert (folder / "reports" / "return_complaints.md").read_text(encoding="utf-8") == REPORT
    assert "report reports/return_complaints.md" in out
    assert re.fullmatch(r"bill calls=7 tokens_in=700 tokens_out=70 seconds=\d+\.\d", out[-1])
    assert model.calls == 7


def test_nothing_is_written_before_the_person_answers(scripted, capsys):
    folder, _ = scripted
    lab = runpy.run_path(str(LAB), run_name="__main__")
    capsys.readouterr()
    (folder / "reports" / "return_complaints.md").unlink()
    agent = lab["build_agent"](research_model(), lab["make_real_backend"](folder))
    run = {"configurable": {"thread_id": "t"}, "recursion_limit": 40}
    agent.invoke({"messages": [{"role": "user", "content": "returns"}]}, run)
    request = agent.get_state(run).interrupts[0].value["action_requests"][0]
    assert request["name"] == "write_file" and request["args"]["file_path"] == REPORT_PATH
    assert not (folder / "reports" / "return_complaints.md").exists()


def test_typed_pieces_match_the_package(scripted, tmp_path, capsys):
    folder, _ = scripted
    lab = runpy.run_path(str(LAB), run_name="__main__")
    capsys.readouterr()
    mine, package = lab["make_real_backend"](tmp_path / "a"), agent_mod.make_real_backend(tmp_path / "b")
    assert type(mine) is type(package) and mine.virtual_mode is package.virtual_mode is True
    assert (tmp_path / "a" / "reports").is_dir() and (tmp_path / "b" / "reports").is_dir()
    built = lab["build_agent"](research_model(), mine)
    plain = agent_mod.build_research_agent(model=research_model(), backend=package)
    assert set(built.get_graph().nodes) - set(plain.get_graph().nodes) == {"HumanInTheLoopMiddleware.after_model"}
    assert isinstance(built.checkpointer, InMemorySaver) and plain.checkpointer is None
    lab["run_with_approval"](built, {"messages": [{"role": "user", "content": "r"}]}, {"configurable": {"thread_id": "a"}})
    plain.invoke({"messages": [{"role": "user", "content": "r"}]})
    assert (tmp_path / "a" / "reports" / "return_complaints.md").read_text(encoding="utf-8") == REPORT
    assert (tmp_path / "b" / "reports" / "return_complaints.md").read_text(encoding="utf-8") == REPORT


def test_break_rooted_at_reports_lands_one_folder_deeper(scripted, tmp_path, capsys):
    folder, _ = scripted
    broken = lab_copy(LAB, tmp_path, ROOT_LINE, 'backend = make_real_backend(ROOT / "reports")\n')
    runpy.run_path(str(broken), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    assert "backend root " + (folder / "reports").resolve().as_posix() in out
    assert "parked write_file " + REPORT_PATH + " | approved" in out  # the agent asks for the same path
    assert "   reports/reports/return_complaints.md" in out
    assert (folder / "reports" / "reports" / "return_complaints.md").is_file()
    assert not (folder / "reports" / "return_complaints.md").exists()
