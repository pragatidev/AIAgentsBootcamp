# %%
"""Lab 24.3: the same tickets through a chain, a router and an agent, and the bill.

What we build: a meter, and our own price list. Three real DataFlow tickets, an order (T-3002), a policy
question (T-3003) and a duplicate charge (T-3005), go through the three graphs you built in Part 4: the chain
(build_v1_triage: classify, lookup, reply), the router (build_v2_route: classify, then one of three desks) and
the agent (build_v2_tools: the model and its tools in a loop). You type the meter: CallCounter, a callback
handler that counts every model call and adds up the tokens each call reports, and run_metered, which runs a
graph once under a fresh counter and returns the path it took, the calls, the tokens and the seconds.

What you learn: a bill is the sum of every model call in a run, read from the model's own usage reports, never
estimated and never read off the last message. The callback sees calls that leave nothing in the state: the
chain's and the router's one call is a structured-output call, and its answer is a route, not a message. You
also learn the second thing a shape costs: how many paths a test can pin. A chain has one, a router one per
road, and an agent has no fixed roads at all, so a test pins its outcome and its cap.

What will be true on your screen (lecture 24.3): the model line and the versions, then one table of nine rows
(shape, ticket, path, calls, tokens in, tokens out, seconds), one model call on every chain and router row and
two or more on every agent row, the paths a test can pin (1, 3, and outcome and cap with recursion_limit 10),
the note on what the seconds mean, and last the bill for all nine runs. With the break, the chain and router
rows read zero calls and zero tokens, and every agent row reads one call, the last one.
"""

from importlib.metadata import version
from pathlib import Path
import json
import sys
import threading
import time

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import HumanMessage
from langchain_core.outputs import LLMResult

import config
from dataflow.graphs.v1_triage import build_v1_triage
from dataflow.graphs.v2_route import build_v2_route
from dataflow.graphs.v2_tools import build_v2_tools
from dataflow.patterns.meter import bill_line, last_message_bill, total_bill

chat = config.get_chat_model()
print("model", type(chat).__name__, getattr(chat, "model", None) or getattr(chat, "model_name", None))
print("langchain-core", version("langchain-core"))
print("langgraph", version("langgraph"))


# %%
# TYPE THIS: CallCounter and run_metered. The signatures and docstrings are given; you type the rest.
# The package's finished version is CallCounter and run_metered in dataflow/patterns/meter.py (lines 24 to 56).
class CallCounter(BaseCallbackHandler):
    """Counts every model call in a run and adds up the tokens each call reports."""

    def __init__(self) -> None:
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self._lock = threading.Lock()  # parallel nodes report from their own threads

    def on_llm_end(self, response: LLMResult, **kwargs) -> None:
        with self._lock:
            self.calls += 1
            for generations in response.generations:
                for generation in generations:
                    usage = getattr(getattr(generation, "message", None), "usage_metadata", None) or {}
                    self.tokens_in += int(usage.get("input_tokens") or 0)
                    self.tokens_out += int(usage.get("output_tokens") or 0)


def run_metered(graph, inputs, config=None) -> dict:
    """Run the graph once. Return its path, final state, calls, tokens in and out, and seconds."""
    counter = CallCounter()
    run_config = {**(config or {}), "callbacks": [*(config or {}).get("callbacks", []), counter]}
    path, state = [], {}
    started = time.perf_counter()
    for mode, chunk in graph.stream(inputs, run_config, stream_mode=["updates", "values"]):
        if mode == "updates":
            path += [name for name in chunk if not name.startswith("__")]
        else:
            state = chunk
    seconds = round(time.perf_counter() - started, 1)
    bill = {"calls": counter.calls, "tokens_in": counter.tokens_in, "tokens_out": counter.tokens_out}
    return {"path": path, "state": state, **bill, "seconds": seconds}


# BREAK: in run_metered, change the bill line to bill = last_message_bill(state) and run. That reads the bill off
# the final state's last AI message, the way it is tempting to. The chain and router rows drop to zero calls and
# zero tokens (their one call was structured output and left no message in the state), and every agent row shows
# one call, the last lap, where there were two or more. Put it back and run.

# %%
# Given, and walked line by line: the tickets, the three shapes, and how many paths a test can pin on each.
TICKET_IDS = ["T-3002", "T-3003", "T-3005"]
rows = [json.loads(line) for line in (root / "dataflow" / "data" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()]
TICKETS = {row["ticket_id"]: row["text"] for row in rows if row["ticket_id"] in TICKET_IDS}

SHAPES = [
    ("chain", build_v1_triage(model=chat), lambda text: {"ticket": text}),
    ("router", build_v2_route(model=chat), lambda text: {"ticket": text}),
    ("agent", build_v2_tools(model=chat), lambda text: {"messages": [HumanMessage(content=text)]}),
]


def paths_a_test_can_pin(graph) -> str:
    """Count the roads from start to end on the drawing. A loop the model steers has no fixed count."""
    nexts = {}
    for edge in graph.get_graph().edges:
        nexts.setdefault(edge.source, []).append(edge.target)

    def loops(node, seen):
        return any(n in seen or loops(n, seen | {n}) for n in nexts.get(node, []))

    if loops("__start__", {"__start__"}):
        return f"outcome and cap (recursion_limit {graph.config['recursion_limit']})"

    def roads(node):
        return 1 if node == "__end__" else sum(roads(n) for n in nexts.get(node, []))

    return str(roads("__start__"))


# %%
bills = []
print("shape\tticket\tpath\tcalls\ttokens_in\ttokens_out\tseconds")
for shape, graph, inputs in SHAPES:
    for ticket_id in TICKET_IDS:
        bill = run_metered(graph, inputs(TICKETS[ticket_id]))
        bills.append(bill)
        cells = [shape, ticket_id, " > ".join(bill["path"]), bill["calls"], bill["tokens_in"], bill["tokens_out"], bill["seconds"]]
        print("\t".join(str(cell) for cell in cells))

# %%
print("paths a test can pin")
for shape, graph, _ in SHAPES:
    print(shape, paths_a_test_can_pin(graph))
if type(chat).__name__ == "ChatOllama":
    print("note on a local model the seconds are this machine's; the calls and tokens are what carry to any provider")
else:
    print("note on a hosted model the seconds include the network; the calls and tokens are what you are billed for")
print(bill_line(total_bill(bills)))
