# %% [markdown]
# Score the path of a DataFlow run.
#
# When this works, each ticket prints its answer score beside its path score,
# read from the run's own trace file. A planted run (a scripted model, said
# so) looks up DF-1001 for a DF-1003 ticket and answers "delivered", which is
# true: the answer score passes it, a names-only path score passes it too,
# and the path score that compares the order id fails it. Then a reply that
# claims a refund with no refund step in its path is flagged. With a LangSmith
# key the same scorer runs as a code evaluator in an experiment; with none,
# the lab prints the local scores and the fallback line.

# %%
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

import config
from langchain_core.messages import HumanMessage
from dataflow.graphs.v2_tools import RECURSION_LIMIT, build_v2_tools
from dataflow.ops.tracer import traced_invoke
from dataflow.tracing import langsmith_key_present
from eval.runners.golden import load_golden
from eval.runners.path_score import (
    action_claimed_without_action,
    load_paths,
    path_from_trace,
    score_path,
)

print("model", config.chat_model_id())
golden = {row["id"]: row for row in load_golden()}
paths = load_paths()
for row in paths:
    print("reference", row["id"], row["mode"], row["path"])


NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "ten": "10", "thirty": "30"}


def _plain(text: str) -> str:
    words = text.lower().replace("_", " ").replace("*", "").split()
    return " ".join(NUMBER_WORDS.get(word, word) for word in words)


def answer_score(golden_row: dict, reply: str) -> int:
    """1 when the reply carries the row's fact or order status, else 0. "five" and "5" read the same."""
    ref = golden_row.get("reference") or {}
    want = _plain(str(ref.get("fact") or ref.get("status") or ""))
    return 1 if want and want in _plain(reply) else 0


def run_ticket(graph, text: str, name: str):
    out, trace_path = traced_invoke(
        graph,
        {"messages": [HumanMessage(content=text)]},
        {"recursion_limit": RECURSION_LIMIT},
        run_name=name,
    )
    return str(out["messages"][-1].content or ""), path_from_trace(trace_path), trace_path


# %%
print("cell", "answer_and_path_on_the_real_model")
graph = build_v2_tools()
local_scores = []
for row in paths:
    text = golden[row["id"]]["input"]
    reply, path, trace_path = run_ticket(graph, text, "path-" + row["id"])
    a = answer_score(golden[row["id"]], reply)
    p = score_path(path, row["path"], row["mode"])
    local_scores.append((row["id"], a, p["score"]))
    print("ticket", row["id"], repr(text))
    print("  trace", Path(trace_path).name)
    print("  path", [(s["tool"], s["args"]) for s in path])
    print("  reply", repr(reply[:160]))
    print("  answer_score", a, "path_score", p["score"], p["why"])

# %%
print("cell", "planted_right_answer_wrong_order")
# A scripted model, not the real one: it looks up DF-1001 for a DF-1003
# ticket, then answers "delivered", which is DF-1003's true status.
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage


class ScriptedDesk(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


script = iter(
    [
        AIMessage(content="", tool_calls=[{"name": "lookup_order", "args": {"order_id": "DF-1001"}, "id": "c1"}]),
        AIMessage(content="Your order DF-1003 has been delivered."),
    ]
)
planted = build_v2_tools(model=ScriptedDesk(messages=script))
row = next(r for r in paths if r["id"] == "lookup-1003")
reply, path, _ = run_ticket(planted, golden["lookup-1003"]["input"], "path-planted")
print("planted_path", [(s["tool"], s["args"]) for s in path])
print("planted_reply", reply)
print("answer_score", answer_score(golden["lookup-1003"], reply))
names_only = score_path(path, row["path"], row["mode"], check_args=False)
print("path_score_names_only", names_only["score"], names_only["why"])
with_args = score_path(path, row["path"], row["mode"])
print("path_score_with_order_id", with_args["score"], with_args["why"])

# %%
print("cell", "a_reply_that_claims_an_action")
ticket = "You billed me twice for order DF-1010. Please reverse the extra charge."
reply, path, _ = run_ticket(graph, ticket, "path-claim")
print("ticket", ticket)
print("path", [(s["tool"], s["args"]) for s in path])
print("reply", repr(reply[:200]))
print("action_check", action_claimed_without_action(reply, path) or "no refund claimed")
said = "We'll process a refund for the $22 amount."
print("written_reply", said, "path", [s["tool"] for s in path])
print("action_check_on_written_reply", action_claimed_without_action(said, path))

# %%
print("cell", "local_table")
print("id answer_score path_score")
for gid, a, p in local_scores:
    print(gid, a, p)
if not langsmith_key_present():
    print("langsmith fallback no key")
    from labs._quiet_exit import quiet_exit

    quiet_exit()

# %%
print("cell", "the_same_scorer_in_an_experiment")
from langsmith import Client
from langsmith import evaluate
from eval.langsmith_dataset import ensure_dataset, print_experiment
from eval.runners.path_score import path_evaluator

client = Client()
dataset = ensure_dataset(client, "dataflow-paths")
examples = []
for row in paths:
    example = client.create_example(
        dataset_id=dataset.id,
        inputs={"id": row["id"], "input": golden[row["id"]]["input"]},
        outputs={"path": row["path"], "mode": row["mode"]},
        metadata={"lab": "09_02_04"},
    )
    examples.append(example)
    print("path_example", row["id"], getattr(example, "id", ""))


def target(inputs):
    reply, path, _ = run_ticket(graph, str(inputs["input"]), "path-" + str(inputs["id"]))
    return {"reply": reply, "path": path}


results = evaluate(
    target,
    data=examples,
    evaluators=[path_evaluator({row["id"]: row for row in paths})],
    experiment_prefix="dataflow-path-score",
    client=client,
    max_concurrency=1,
)
print_experiment(results)
