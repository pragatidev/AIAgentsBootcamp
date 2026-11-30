# %%
"""Lab 26.2: create_deep_agent for a research task.

What we build: the research and report agent, built here by hand from the package's pieces. create_deep_agent gets
the course model, three document tools (list_documents, read_document, search_policy), the job as a system prompt,
one subagent called reader, a StateBackend so the agent's files live in the graph's state, and one line of
middleware that adds a to-do list. Then one run on the returns question, streamed so every step shows.

What you learn: what the harness adds to the plain agent loop. The file tools (ls, read_file, write_file and
friends) and the task tool come with create_deep_agent; the to-do list does not on this version (deepagents
0.7.13), so the build adds it with TodoListMiddleware. The reader's spec is four fields: a name the agent calls it
by, a description the agent reads to decide, its own prompt, and one tool. task sends the reader one description
and gets back only the reader's last message. Whether the agent calls task at all is the model's choice.

What will be true on your screen (lecture 26.2): the model line and three versions, the reader's spec, the question,
one line for each tool the agent asked for, in order, and the to-do list each time it changed, with each item's
status; then `task called: yes` or `task called: no`, what each task sent and got back if there was one, the
virtual files, the report's first lines, a note on the model, and last the bill (a CallCounter on the stream: every
model call, the reader's included). With the break, the agent has no write_todos tool and the final state has no
todos key, so no to-do line prints. What the model does without a plan is its choice: it may still name write_todos,
because the prompt asks for it, and get an error back; or it may skip the job's steps altogether.
"""

from importlib.metadata import version
from pathlib import Path
import json
import sys
import time

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from deepagents import create_deep_agent
from deepagents.backends import StateBackend
from langchain.agents.middleware import TodoListMiddleware

import config
from dataflow.patterns.meter import CallCounter, bill_line
from research_agent.agent import DEFAULT_SUBAGENTS, RESEARCH_SYSTEM, RESEARCH_TOOLS, files_from_state, report_from_state

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))
print("deepagents", version("deepagents"))

# %%
# Given, and walked field by field: the reader's spec from the package (research_agent/agent.py lines 26 to 36).
reader = DEFAULT_SUBAGENTS[0]
print("reader spec | name", reader["name"], "| tools", [t.name for t in reader["tools"]])
print("   description:", reader["description"])


def short(args: dict) -> str:
    """A tool call's arguments on one line, cut at 100 characters."""
    text = json.dumps(args, ensure_ascii=False)
    return text if len(text) <= 100 else text[:97] + "..."


# %%
# TYPE THIS: build_agent and watch. The signature and docstring are given; you type the rest.
# The package's finished build is build_research_agent in research_agent/agent.py (lines 117 to 131). watch has no
# package copy: the package's command (research_agent/__main__.py) runs invoke, not a stream.
def build_agent(chat):
    """The research agent: the model, three document tools, the job, the reader, files in state, and a plan."""
    return create_deep_agent(
        model=chat,
        tools=RESEARCH_TOOLS,
        system_prompt=RESEARCH_SYSTEM,
        subagents=DEFAULT_SUBAGENTS,
        backend=StateBackend(),
        middleware=[TodoListMiddleware()],
    )


def watch(agent, inputs, config):
    """Stream one run. Print each tool the agent asks for and the to-do list each time it changes."""
    asked, todos, state = [], None, {}
    for mode, chunk in agent.stream(inputs, config, stream_mode=["updates", "values"]):
        if mode == "values":
            state = chunk
            continue
        for update in chunk.values():
            if not isinstance(update, dict):
                continue
            for message in update.get("messages") or []:
                for call in getattr(message, "tool_calls", None) or []:
                    asked.append(call)
                    print("tool", call["name"], short(call["args"]))
            if "todos" in update and update["todos"] != todos:
                todos = update["todos"]
                print("todos", " | ".join(f"{item['status']}: {item['content']}" for item in todos))
    return asked, state


# BREAK: in build_agent, delete the line middleware=[TodoListMiddleware()], and run. On this version nothing else
# adds a plan, so the agent has no write_todos tool: no todos line prints and the final state has no todos key. Read
# the tool lines and the report line to see what the model did without one. Put it back and run.

# %%
QUESTION = (
    "What are the main reasons customers ask for returns or refunds, "
    "and which policy lines apply? Write a short report with sources."
)
RECURSION_LIMIT = 40
print("question", QUESTION)
meter = CallCounter()
started = time.perf_counter()
asked, state = watch(
    build_agent(chat),
    {"messages": [{"role": "user", "content": QUESTION}]},
    {"recursion_limit": RECURSION_LIMIT, "callbacks": [meter]},
)
seconds = round(time.perf_counter() - started, 1)

# %%
tasks = [call for call in asked if call["name"] == "task"]
print("task called:", "yes" if tasks else "no")
answers = {m.tool_call_id: m.content for m in state.get("messages", []) if m.type == "tool"}
for call in tasks:
    print("   task sent to", call["args"].get("subagent_type"), ":", call["args"].get("description"))
    answer = " ".join(str(answers.get(call["id"], "")).split())
    print("   task got back", len(answer), "characters:", answer[:240])
print("state has a todos key:", "todos" in state)
print("virtual files", sorted(files_from_state(state)))
path, text = report_from_state(state)
if text:
    print("report", path)
    for line in text.splitlines()[:12]:
        print("   " + line)
else:
    print("report none: the agent wrote no report file")
if type(chat).__name__ == "ChatOllama":
    print("note on a local 8B model, whether the agent hands a file to the reader is its choice on the day; the bill counts the reader's calls if it ran")
else:
    print("note a hosted model makes its own choice about task; the bill counts every subagent call")
print(bill_line({"calls": meter.calls, "tokens_in": meter.tokens_in, "tokens_out": meter.tokens_out, "seconds": seconds}))
