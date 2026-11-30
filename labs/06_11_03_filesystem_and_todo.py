# %%
"""Lab 26.3: real files, and a plan you can watch change.

What we build: the research agent from Lab 26.2 on a real folder. A FilesystemBackend in virtual mode maps the
agent's paths onto the research_agent folder, so /reports/return_complaints.md is a real file under
research_agent/reports/. interrupt_on={"write_file": True} puts a person in front of every file write, and a
checkpointer keeps the parked run so it can be resumed. A loop prints the to-do list each time it changes, and
when a write parks it prints the path the agent wants to write, approves it, and resumes.

What you learn: virtual paths against real ones (the agent always writes /reports/...; the backend's root decides
where on disk that lands); why a person signs before an agent writes to disk; and the shape of the decision on this
version: one parked request holds a list of action_requests, and the resume sends one decision per request,
{"type": "approve"} here (edit, reject and respond are the other three).

What will be true on your screen (lecture 26.3): the model line and three versions, the backend's root folder, the
question, the to-do list on every change, one `parked write_file <path> | approved` line for each write, the files
this run wrote on disk under the root, the report's first lines, a note on the model, and last the bill (a
CallCounter on the stream, every model call counted across the resumes). With the break, the same write lands one
folder deeper, under reports/reports/.
"""

from importlib.metadata import version
from pathlib import Path
import sys
import time

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
from langchain.agents.middleware import TodoListMiddleware
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

import config
from dataflow.patterns.meter import CallCounter, bill_line
from research_agent.agent import DEFAULT_SUBAGENTS, PACKAGE_DIR, RESEARCH_SYSTEM, RESEARCH_TOOLS

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))
print("deepagents", version("deepagents"))
ROOT = PACKAGE_DIR  # the research_agent folder, the same root the package's command uses


# %%
# TYPE THIS: make_real_backend, build_agent and run_with_approval. The signature and docstring are given; you type
# the rest. The package's finished make_real_backend is in research_agent/agent.py (lines 57 to 62) and its build is
# build_research_agent (lines 117 to 131); interrupt_on and the checkpointer are the two arguments this lab adds.
def make_real_backend(root):
    """A real folder for the agent's files. A virtual path like /reports/x.md lands at root/reports/x.md."""
    root = Path(root)
    (root / "reports").mkdir(parents=True, exist_ok=True)
    return FilesystemBackend(root_dir=root, virtual_mode=True)


def build_agent(chat, backend):
    """The research agent on a real folder, with a person in front of every file write."""
    return create_deep_agent(
        model=chat, tools=RESEARCH_TOOLS, system_prompt=RESEARCH_SYSTEM, subagents=DEFAULT_SUBAGENTS,
        backend=backend, middleware=[TodoListMiddleware()],
        interrupt_on={"write_file": True}, checkpointer=InMemorySaver(),
    )


def run_with_approval(agent, inputs, config):
    """Stream the run. Print the to-do list on every change; print and approve each parked write, then resume."""
    todos = None
    while True:
        parked = None
        for chunk in agent.stream(inputs, config, stream_mode="updates"):
            for node, update in chunk.items():
                if node == "__interrupt__":
                    parked = update[0].value
                elif isinstance(update, dict) and "todos" in update and update["todos"] != todos:
                    todos = update["todos"]
                    print("todos", " | ".join(f"{item['status']}: {item['content']}" for item in todos))
        if parked is None:
            return agent.get_state(config).values
        for request in parked["action_requests"]:
            print("parked", request["name"], request["args"].get("file_path"), "| approved")
        inputs = Command(resume={"decisions": [{"type": "approve"} for _ in parked["action_requests"]]})


# BREAK: in the run cell below, change make_real_backend(ROOT) to make_real_backend(ROOT / "reports") and run. The
# agent still writes /reports/return_complaints.md, but the root is now the reports folder, so the file lands at
# reports/reports/return_complaints.md. Put it back and run.

# %%
QUESTION = (
    "What are the main reasons customers ask for returns or refunds, "
    "and which policy lines apply? Write a short report with sources."
)
RECURSION_LIMIT = 40
backend = make_real_backend(ROOT)
print("backend root", Path(backend.cwd).as_posix())
print("question", QUESTION)
meter = CallCounter()
started = time.perf_counter()
clock = time.time() - 1  # files this run writes are newer than this
run_config = {"configurable": {"thread_id": "lab-26-3"}, "recursion_limit": RECURSION_LIMIT, "callbacks": [meter]}
state = run_with_approval(build_agent(chat, backend), {"messages": [{"role": "user", "content": QUESTION}]}, run_config)
seconds = round(time.perf_counter() - started, 1)

# %%
written = sorted(p for p in Path(ROOT).rglob("*") if p.is_file() and p.stat().st_mtime >= clock)
print("files this run wrote under", Path(ROOT).as_posix())
for path in written:
    print("   " + path.relative_to(ROOT).as_posix())
reports = [p for p in written if p.suffix == ".md" and p.name != "notes.md"]
if reports:
    print("report", reports[-1].relative_to(ROOT).as_posix())
    for line in reports[-1].read_text(encoding="utf-8").splitlines()[:12]:
        print("   " + line)
else:
    print("report none: the agent wrote no report file")
print("messages", len(state.get("messages", [])))
if type(chat).__name__ == "ChatOllama":
    print("note on a local 8B model the plan and the files are its choices on the day; the person approves every write either way")
else:
    print("note a hosted model makes its own plan; the person approves every write either way")
print(bill_line({"calls": meter.calls, "tokens_in": meter.tokens_in, "tokens_out": meter.tokens_out, "seconds": seconds}))
