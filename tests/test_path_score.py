"""9.2 path score (21.9). Offline: a fixture trace, a scripted desk, no Ollama."""

import json

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage

from dataflow.graphs.v2_tools import build_v2_tools
from dataflow.ops.tracer import traced_invoke
from eval.runners.golden import load_golden
from eval.runners.path_score import (
    action_claimed_without_action,
    load_paths,
    path_from_messages,
    path_from_trace,
    score_path,
)

LOOKUP_1003 = [{"tool": "lookup_order", "args": {"order_id": "DF-1003"}}]


def _trace(tmp_path, steps):
    path = tmp_path / "run.jsonl"
    rows = [{"id": "r", "kind": "run", "started_at": "2026-12-16T10:00:00"}]
    for i, (tool, args) in enumerate(steps):
        rows.append({"id": f"t{i}", "kind": "tool", "tool": tool, "args": args, "started_at": f"2026-12-16T10:00:0{i + 1}"})
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def test_a_trace_with_the_right_path_scores_1(tmp_path):
    path = path_from_trace(_trace(tmp_path, [("lookup_order", {"order_id": "DF-1003"})]))
    assert path == LOOKUP_1003
    assert score_path(path, LOOKUP_1003, "exact")["score"] == 1


def test_the_wrong_order_id_scores_0_and_names_it(tmp_path):
    path = path_from_trace(_trace(tmp_path, [("lookup_order", {"order_id": "DF-1001"})]))
    assert score_path(path, LOOKUP_1003, "in_order", check_args=False)["score"] == 1
    result = score_path(path, LOOKUP_1003, "in_order")
    assert result["score"] == 0
    assert "DF-1001" in result["why"] and "DF-1003" in result["why"]


def test_extras_are_allowed_in_order_but_not_exact(tmp_path):
    path = path_from_trace(_trace(tmp_path, [("search_policy", {"query": "orders"}), ("lookup_order", {"order_id": "DF-1003"})]))
    assert score_path(path, LOOKUP_1003, "in_order")["score"] == 1
    assert score_path(path, LOOKUP_1003, "exact")["score"] == 0
    two = [{"tool": "lookup_order"}, {"tool": "search_policy"}]
    assert score_path(path, two, "in_order")["score"] == 0
    assert score_path(path, two, "must_include")["score"] == 1


def test_a_refund_promise_with_no_refund_step_is_flagged():
    path = [{"tool": "lookup_order", "args": {"order_id": "DF-1010"}}]
    assert "claims a refund" in action_claimed_without_action("We'll process a refund for the $22 amount.", path)
    assert action_claimed_without_action("I cannot issue a refund for this order.", path) is None
    assert action_claimed_without_action("Order DF-1010 was returned.", path) is None
    assert action_claimed_without_action("Your refund has been issued.", path + [{"tool": "issue_refund", "args": {}}]) is None


def test_every_reference_path_names_a_golden_row():
    ids = {row["id"] for row in load_golden()}
    for row in load_paths():
        assert row["id"] in ids
        assert row["mode"] in {"exact", "in_order", "must_include"}
        assert row["path"]


def test_the_scripted_wrong_lookup_reads_the_same_from_trace_and_messages(tmp_path, monkeypatch):
    from dataflow.ops import tracer

    monkeypatch.setattr(tracer, "TRACES_DIR", tmp_path)
    script = iter(
        [
            AIMessage(content="", tool_calls=[{"name": "lookup_order", "args": {"order_id": "DF-1001"}, "id": "c1"}]),
            AIMessage(content="Your order DF-1003 has been delivered."),
        ]
    )

    class Scripted(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    graph = build_v2_tools(model=Scripted(messages=script))
    out, trace_path = traced_invoke(graph, {"messages": [HumanMessage(content="Where is order DF-1003?")]}, run_name="test-path")
    from_trace = path_from_trace(trace_path)
    assert from_trace == path_from_messages(out["messages"])
    assert score_path(from_trace, LOOKUP_1003)["score"] == 0
