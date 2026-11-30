# %%
"""Lab 25.3: a lead agent that calls worker agents as tools.

What we build: the docs' subagents pattern on the DataFlow knowledge base. The worker is a whole agent: create_agent
with one tool, retrieve, over the Section 8 index, and its own short prompt. You type research_policy, the tool
that runs the worker on one sub-question and hands back only the worker's last message, and the lead, a second
agent whose only tool is research_policy. Then one question from a support person that needs several readings:
the window, opened items, and where a refund goes.

What you learn: the lead decides, turn by turn, how many times to call the worker and with what sub-question; the
tool's description is its only guide. Each worker runs its own loop in its own context and sees only its
sub-question. Only the worker's final text comes back, as one tool message, so the worker's reading never sits in
the lead's context. That is context isolation, the reason the pattern exists, and the meter shows what it saves.

What will be true on your screen (lecture 25.3): the model line and the versions, the question, each of the
lead's model calls with its tokens in and out and how many sub-questions it sent, then one row per worker run (its
sub-question, its own calls and tokens, and what it returned), the message types in the lead's state with no
retrieve message among them, the lead's answer, the note on the model, and last three lines: the lead's bill,
the workers' bill, and the total. Whether the lead splits the question at all is the model's choice on the day;
the screen shows what it did. With the break, the lead's tool messages hold each worker's whole history, and the
lead's next call reads many times more tokens in.
"""

from importlib.metadata import version
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langchain.agents import create_agent
from langchain.tools import tool

import config
from dataflow.graphs.v7_orchestrator import LEAD_SYSTEM, WORKER_SYSTEM, WorkerRuns, workers_bill
from dataflow.patterns.meter import bill_line, run_metered
from dataflow.tools.retrieve import get_index, retrieve

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))

# %%
# Given, and walked line by line: the worker. One tool, retrieve, over the Section 8 customer index (opened here
# first, the way the RAG labs open it), and a prompt of its own. workers is the meter's helper for this shape: one
# row per worker run, so each worker's bill can be printed beside the lead's. The package's copy of the worker is
# build_worker in dataflow/graphs/v7_orchestrator.py.
get_index()
workers = WorkerRuns()
worker = create_agent(chat, tools=[retrieve], system_prompt=WORKER_SYSTEM, name="worker").with_config(callbacks=[workers])


# %%
# TYPE THIS: research_policy and the lead. The signature and docstring are given; you type the rest.
# The package's finished version is make_research_policy and build_policy_lead in dataflow/graphs/v7_orchestrator.py
# (lines 59 to 84).
@tool
def research_policy(question: str) -> str:
    """Ask the policy researcher one focused question about DataFlow's customer policies (returns,
    refunds, payments, shipping). It reads the policy pages itself and answers in a few sentences with
    the source file. Call it once for each part of a question."""
    messages = [{"role": "user", "content": question}]
    result = worker.invoke({"messages": messages})
    return result["messages"][-1].text


lead = create_agent(
    chat,
    tools=[research_policy],
    system_prompt=LEAD_SYSTEM,
    name="lead",
)

# BREAK: in research_policy, change the return line to return str(result["messages"]) and run. The worker's whole
# history (its question, its retrieve call, every passage it read, its answer) now comes back as the tool message,
# so it lands in the lead's context. Read the lead's second call: its tokens in jump many times over, and so does
# the lead's bill, for the same answer. Put it back and run.

# %%
QUESTION = (
    "A customer bought a desk lamp forty days ago, opened it, and wants the refund on a different card. "
    "What do our policies say about the window, opened items, and where a refund goes?"
)
print("question", QUESTION)
total = run_metered(lead, {"messages": [{"role": "user", "content": QUESTION}]})
messages = total["state"]["messages"]

for n, message in enumerate([m for m in messages if m.type == "ai"], 1):
    usage = message.usage_metadata or {}
    asks = [call["args"].get("question") for call in message.tool_calls if call["name"] == "research_policy"]
    print("lead call", n, "tokens_in", usage.get("input_tokens"), "tokens_out", usage.get("output_tokens"), "| sub-questions sent", len(asks))
    for question in asks:
        print("   research_policy:", question)

returned = {m.tool_call_id: m.content for m in messages if m.type == "tool"}
asked = {call["id"]: call["args"].get("question") for m in messages if m.type == "ai" for call in m.tool_calls}
print("lead called research_policy", len(returned), "times")
for n, run in enumerate(workers.runs, 1):
    seconds = round((run["end"] or run["start"]) - run["start"], 1)
    print("worker", n, "| calls", run["calls"], "tokens_in", run["tokens_in"], "tokens_out", run["tokens_out"], "seconds", seconds)
    print("   asked:", run["question"])
    answer = next((text for cid, text in returned.items() if asked.get(cid) == run["question"]), "")
    print("   returned", len(answer), "characters:", " ".join(answer.split())[:240])

print("lead state", " ".join(m.type for m in messages))
print("retrieve messages in the lead's state", sum(1 for m in messages if m.type == "tool" and m.name == "retrieve"))
print("answer", " ".join(messages[-1].text.split()))

# %%
spent = workers_bill(workers.runs)
lead_bill = {key: total[key] - spent[key] for key in ("calls", "tokens_in", "tokens_out")}
lead_bill["seconds"] = round(max(total["seconds"] - spent["seconds"], 0.0), 1)
if type(chat).__name__ == "ChatOllama":
    print("note one local Ollama server serves the lead and every worker; how many calls it runs at once is its choice, so the seconds are this machine's")
else:
    print("note on a hosted model the workers' calls can run side by side; the calls and tokens are what you are billed for")
print("lead", bill_line(lead_bill))
print("workers", bill_line(spent))
print(bill_line(total))
