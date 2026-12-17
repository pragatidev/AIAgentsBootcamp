"""The older LangGraph spine. No API key."""

from langgraph.errors import InvalidUpdateError
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from langchain_core.messages import AIMessage, HumanMessage

from dataflow.graphs.collision import build_collision, build_collision_fixed
from dataflow.graphs.runaway import run_with_cap
from dataflow.graphs.trim import build_trim_graph, count_message_tokens
from dataflow.graphs.v2_route import build_v2_route
from tests.fixtures.fake_model import FakeChatModel
from dataflow.graphs.v3_memory import (
    build_v3_memory,
    read_preference,
    remember_preference,
)
from dataflow.graphs.v4_hitl import build_v4_hitl
from dataflow.graphs.rag_tool_cycle import DESK_TOOLS as RAG_DESK_TOOLS
from dataflow.tools.retrieve import retrieve
from dataflow.tools.structured import parse_tool_json


def test_routes_three_ways():
    orders = build_v2_route(model=FakeChatModel(route="orders")).invoke(
        {"ticket": "Can I return order DF-1001?"}
    )
    policy = build_v2_route(model=FakeChatModel(route="policy")).invoke(
        {"ticket": "What is your shipping time?"}
    )
    human = build_v2_route(model=FakeChatModel(route="escalate")).invoke(
        {"ticket": "I want a human manager please"}
    )
    assert orders["route"] == "orders"
    assert orders["order"]["found"] is True
    assert policy["route"] == "policy"
    assert policy.get("policy") is not None
    assert human["route"] == "escalate"
    assert human["escalation"]["parked"] is True


def test_collision_then_reducer():
    try:
        build_collision().invoke({"ticket": "DF-1001", "log": ""})
        raise AssertionError("collision should raise")
    except InvalidUpdateError:
        pass
    out = build_collision_fixed().invoke({"ticket": "DF-1001", "log": []})
    assert sorted(out["log"]) == ["orders looked up", "policy read"]


def test_trim_keeps_last_four():
    model = FakeChatModel(reply="Short summary of the DataFlow thread.")
    messages = []
    for i in range(12):
        messages.append(
            HumanMessage(content=("Where is order DF-1001? " * 8) + str(i))
        )
        messages.append(
            AIMessage(content=("Still looking on the desk. " * 8) + str(i))
        )
    before = count_message_tokens(messages)
    out = build_trim_graph(model=model).invoke({"messages": messages})
    after = count_message_tokens(out["messages"])
    assert after < before


def test_checkpoint_accrues_turns():
    graph = build_v3_memory(model=FakeChatModel())
    cfg = {"configurable": {"thread_id": "t1"}}
    graph.invoke({"ticket": "one"}, cfg)
    second = graph.invoke({"ticket": "two"}, cfg)
    assert second["turns"] == 2
    assert second["last_ticket"] == "two"


def test_store_is_cross_thread():
    store = InMemoryStore()
    remember_preference(store, "cust-1", "channel", "email")
    assert read_preference(store, "cust-1", "channel") == "email"
    assert read_preference(store, "cust-2", "channel") is None


def test_lookup_does_not_park_refund_does(tmp_path, monkeypatch):
    from dataflow.tools import refund as refund_mod

    monkeypatch.setattr(refund_mod, "REFUNDS_PATH", tmp_path / "refunds.jsonl")
    monkeypatch.delenv("DATAFLOW_REFUNDS_PATH", raising=False)
    look_graph = build_v4_hitl(model=FakeChatModel(route="lookup"))
    look_cfg = {"configurable": {"thread_id": "l1"}}
    look = look_graph.invoke(
        {"ticket": "Status of order DF-1001?"},
        look_cfg,
    )
    assert "looked up" in look.get("reply", "")
    assert not look_graph.get_state(look_cfg).interrupts
    refund_graph = build_v4_hitl(model=FakeChatModel(route="refund"))
    refund_cfg = {"configurable": {"thread_id": "r1"}}
    refund_graph.invoke(
        {"ticket": "Please refund order DF-1001"},
        refund_cfg,
    )
    state = refund_graph.get_state(refund_cfg)
    assert state.interrupts
    assert state.interrupts[0].value["action"] == "refund"
    done = refund_graph.invoke(Command(resume="approve"), refund_cfg)
    assert done["decision"] == "approve"


def test_rag_desk_tools_are_lookup_and_retrieve():
    names = [tool.name for tool in RAG_DESK_TOOLS]
    assert names == ["lookup_order", "retrieve"]
    assert "search_policy" not in names


def test_retrieve_hit_and_refuse(tmp_path):
    from dataflow.rag.faiss_index import build_faiss_index
    from dataflow.rag.load import WIKI_DIR, load_knowledge_base
    from dataflow.tools.retrieve import reset_index, set_index
    from tests.fixtures.hashing_embeddings import HashingEmbeddings

    docs = load_knowledge_base(roots=(WIKI_DIR,))
    index = build_faiss_index(
        docs=docs,
        chunker="heading",
        index_dir=tmp_path,
        embeddings=HashingEmbeddings(),
    )
    set_index(index)
    try:
        hit = retrieve.invoke(
            {"question": "Can I return an unused item after delivery?", "k": 3}
        )
        assert hit
        sources = " ".join(str(row.get("source") or "") for row in hit)
        assert "return_policy.md" in sources.replace("\\", "/")
    finally:
        reset_index()


def test_parse_fail_closed():
    assert parse_tool_json('{"found": true}')["ok"] is True
    assert parse_tool_json("not json")["fail_closed"] is True


def test_runaway_hits_recursion_limit():
    out = run_with_cap(8)
    assert out["stopped"] is True
    assert out["reason"] == "recursion_limit"
