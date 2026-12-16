"""Lab 13.02.03 (30.2): the same refund-policy Skill, loaded the other way, by the model inside a deep agent.

What we build: nothing new in the Skill. 13_02_02 loads it the code-decides way: one structured chooser call picks it,
your code pastes the body. Here the same folder goes to create_deep_agent(skills=...), the agent from the deep agents
part, and the model decides: deepagents' SkillsMiddleware puts each Skill's name, description and a "Read ... for full
instructions" line in the system prompt, and the model opens SKILL.md with its own read tool when it chooses to.

What will be true on your screen: the three lines the middleware writes into the prompt for this Skill (no model),
then a refund ask and a billing ask on the live model, each with the tool calls it made, whether it opened SKILL.md and
the reference, and its reply. The Skill folder is copied to a temp folder and never edited. Whatever the small model
does is printed as it happened: the model-decides path is only as good as the model's choice, and the code-decides path
is the one you can test.
"""

# %%
from pathlib import Path
import shutil
import sys
import tempfile

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

from importlib.metadata import version

from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
from deepagents.middleware.skills import SkillsMiddleware, _list_skills
from langchain_core.messages import HumanMessage

import config
from dataflow.skills.loader import SKILLS_ROOT
from dataflow.tools.orders import lookup_order

print("model", config.chat_model_id(), "| deepagents", version("deepagents"))
work = Path(tempfile.mkdtemp(prefix="skills-deep-agent-"))
shutil.copytree(SKILLS_ROOT / "refund-policy", work / "skills" / "refund-policy", ignore=shutil.ignore_patterns("__pycache__"))
backend = FilesystemBackend(root_dir=work, virtual_mode=True)
print("skill_folder_copied_to", (work / "skills" / "refund-policy").as_posix())

# %%
print("cell", "what_the_model_sees")
found = _list_skills(backend, "/skills/")
for skill in found:
    print("found", skill["name"], "| path", skill["path"], "| allowed_tools", skill["allowed_tools"])
print("prompt_lines")
print(SkillsMiddleware(backend=backend, sources=["/skills/"])._format_skills_list(found))

# %%
print("cell", "the_model_decides")
agent = create_deep_agent(
    model=config.get_chat_model(),
    tools=[lookup_order],
    system_prompt="You are the DataFlow support desk.",
    skills=["/skills/"],
    backend=backend,
)
for ask in ("Please refund order DF-1001, the lamp is unused", "How much is an extra user on Professional?"):
    out = agent.invoke({"messages": [HumanMessage(content=ask)]})
    calls = []
    for message in out["messages"]:
        for call in getattr(message, "tool_calls", None) or []:
            calls.append((call.get("name"), {k: str(v)[:80] for k, v in (call.get("args") or {}).items()}))
    paths = " ".join(str(args) for _, args in calls)
    print("ask", ask)
    print("   tool_calls", calls)
    print("   opened_skill_md", "refund-policy/SKILL.md" in paths, "| opened_reference", "policy_lines.md" in paths)
    print("   reply", str(out["messages"][-1].content)[:400].replace("\n", " ") or "(empty)")

# %% [markdown]
# restore: the lab wrote only to its temp folder; delete this cell to keep it

# %%
print("cell", "restore")
shutil.rmtree(work, ignore_errors=True)
print("temp_removed", not work.exists())
print("committed_skill_untouched", (SKILLS_ROOT / "refund-policy" / "SKILL.md").is_file())
