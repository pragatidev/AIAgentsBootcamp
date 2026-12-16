"""Lab 13.02.03 (30.2): deepagents' SkillsMiddleware finds the course's Skill. No model."""

import shutil
from pathlib import Path

from deepagents.backends import FilesystemBackend
from deepagents.middleware.skills import SkillsMiddleware, _list_skills

from dataflow.skills.loader import SKILLS_ROOT, load_skills

LAB = Path(__file__).resolve().parents[1] / "labs" / "13_02_03_skill_in_deep_agent.py"


def test_the_middleware_lists_the_skill_with_its_description_and_the_read_line(tmp_path):
    shutil.copytree(SKILLS_ROOT / "refund-policy", tmp_path / "skills" / "refund-policy")
    backend = FilesystemBackend(root_dir=tmp_path, virtual_mode=True)
    found = _list_skills(backend, "/skills/")
    assert [s["name"] for s in found] == ["refund-policy"]
    ours = load_skills()[0]
    assert found[0]["allowed_tools"] == ours["allowed-tools"] == ["lookup_order", "retrieve", "decline_refund"]
    lines = SkillsMiddleware(backend=backend, sources=["/skills/"])._format_skills_list(found)
    assert "**refund-policy**: " + ours["description"] in lines
    assert "Allowed tools: lookup_order, retrieve, decline_refund" in lines
    assert "Read `/skills/refund-policy/SKILL.md` for full instructions" in lines


def test_the_lab_copies_the_folder_and_never_edits_it():
    text = LAB.read_text(encoding="utf-8")
    assert "shutil.copytree(SKILLS_ROOT / \"refund-policy\"" in text
    assert "write_text" not in text
