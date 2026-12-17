"""The memory desk: the create_agent desk from the LangChain section, given a thread and a store.

checkpointer= gives it threads (the conversation a customer comes back to); store= gives it what lasts
across threads (the customer's file). Code decides everything about a memory the model must not:
the namespace comes from the deployment's tenant and the request envelope's customer, never from
the model's text; the order lookup answers only for that customer, by the same envelope; a write
goes through one typed tool whose arguments code checks; every memory is a record with a value, a
source and a date; each kind has a lifetime, and a store that keeps a clock gets it too; the
profile is read before every model call with expired keys dropped; and a forget pages the store
until it is empty and deletes the customer's threads, then checks both for a receipt.

No hand-built graph: the store and checkpointer classes are LangGraph's packages under create_agent.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import ModelRequest, dynamic_prompt
from langchain.tools import ToolRuntime, tool
from langgraph.store.base import BaseStore

from dataflow.context.agent import lookup_my_order as scoped_lookup
from dataflow.envelope import DeskContext
from dataflow.memory.profile import LIFETIMES, profile_namespace

TENANT = "dataflow"
CHANNELS = ("email", "call")
PAGE = 100

SYSTEM = (
    "You are the DataFlow support desk. Answer in one or two short sentences. "
    "When the customer names an order id like DF-1001, call lookup_my_order. "
    "When the customer clearly asks to be emailed or called, call save_contact_preference once."
)


def memory_namespace(tenant: str, customer_id: str) -> tuple[str, ...]:
    """("tenants", tenant, "customers", customer_id): built by code from the deployment and the envelope."""
    return profile_namespace(customer_id, tenant=tenant)


def _now(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    return now if now.tzinfo else now.replace(tzinfo=timezone.utc)


def lifetime(key: str, lifetimes: dict[str, timedelta] | None = None) -> timedelta:
    return (lifetimes or LIFETIMES).get(key, timedelta(days=365))


def remember(
    store: BaseStore,
    namespace: tuple[str, ...],
    key: str,
    value: str,
    source: str,
    written_at: datetime | None = None,
    now: datetime | None = None,
) -> dict:
    """Write one memory as a record: value, source, written_at. One item per fact.

    A store that keeps a clock (SQLite, Postgres) also gets a ttl, the time this kind has left to
    live from written_at, so the store's clock and the record's lifetime agree. The in-memory store
    refuses a ttl, so it gets none.
    """
    written = _now(written_at)
    record = {"value": str(value), "source": str(source), "written_at": written.isoformat()}
    left = written + lifetime(key) - _now(now)
    if getattr(store, "supports_ttl", False):
        store.put(namespace, key, record, ttl=max(left.total_seconds() / 60, 0.01))
    else:
        store.put(namespace, key, record)
    return record


def items_in(store: BaseStore, namespace: tuple[str, ...]) -> list:
    """Every item under a namespace, page by page: one search returns ten unless told otherwise."""
    out, offset = [], 0
    while True:
        page = store.search(namespace, limit=PAGE, offset=offset)
        out.extend(page)
        if len(page) < PAGE:
            return out
        offset += PAGE


def read_memory(
    store: BaseStore,
    namespace: tuple[str, ...],
    now: datetime | None = None,
    lifetimes: dict[str, timedelta] | None = None,
) -> dict[str, Any]:
    """The customer's memories as the model may see them: a record past its kind's lifetime is dropped.

    A store's own clock is not a delete: an expired item comes back from get and search until a
    sweep removes it, so the read checks written_at itself. Read only; the sweep deletes.
    """
    now = _now(now)
    kept: dict[str, Any] = {}
    dropped: list[str] = []
    for item in items_in(store, namespace):
        rec = item.value if isinstance(item.value, dict) else {}
        try:
            written = _now(datetime.fromisoformat(str(rec.get("written_at") or "")))
        except ValueError:
            dropped.append(item.key)
            continue
        if now - written > lifetime(item.key, lifetimes):
            dropped.append(item.key)
            continue
        kept[item.key] = rec
    return {"profile": kept, "dropped": sorted(dropped)}


def profile_line(memory: dict[str, Any]) -> str:
    """What the desk's instructions carry for a profile: the contact channel, then any other fact with its date."""
    profile = dict(memory.get("profile") or {})
    channel = profile.pop("contact_channel", None)
    text = f" Saved preference: contact by {channel['value']}." if channel else ""
    others = [f"{key}: {rec.get('value')} ({str(rec.get('written_at'))[:10]})" for key, rec in sorted(profile.items())]
    return text + (" Also on file: " + "; ".join(others) + "." if others else "")


def save_tool_for(tenant: str = TENANT):
    """The one write the model may ask for, typed: a contact channel from a fixed list, for the caller only."""

    @tool
    def save_contact_preference(channel: Literal["email", "call"], runtime: ToolRuntime[DeskContext]) -> str:
        """Save the customer's stated contact channel, email or call. Only when the customer clearly asks for it."""
        if channel not in CHANNELS:
            return f"refused: {channel!r} is not one of {list(CHANNELS)}"
        ns = memory_namespace(tenant, runtime.context.customer_id)
        remember(runtime.store, ns, "contact_channel", channel, source="stated by the customer")
        return "saved contact_channel=" + channel

    return save_contact_preference


save_contact_preference = save_tool_for(TENANT)


@tool
def lookup_my_order(order_id: str, runtime: ToolRuntime[DeskContext]) -> str:
    """Look up one of this customer's DataFlow orders by id like DF-1001. Another customer's order is a typed miss."""
    # Whose order it may be comes from the request envelope, never from an argument the model fills in.
    return scoped_lookup(order_id, runtime.context.customer_id)


def profile_prompt(tenant: str = TENANT, system: str = SYSTEM, seen: list | None = None, reader: Any = None):
    """A dynamic prompt: before each model call, read the caller's profile and put it in the instructions."""
    read = reader or read_memory

    @dynamic_prompt
    def with_profile(request: ModelRequest) -> str:
        rt = request.runtime
        text = system
        if rt.store is not None:
            text += profile_line(read(rt.store, memory_namespace(tenant, rt.context.customer_id)))
        if seen is not None:
            seen.append(text)
        return text

    return with_profile


def build_memory_desk(
    model: Any = None,
    checkpointer: Any = None,
    store: BaseStore | None = None,
    tenant: str = TENANT,
    tools: list | None = None,
    seen_prompts: list | None = None,
    reader: Any = None,
):
    """create_agent with the caller's order lookup, the typed write, the profile read before each call, a thread and a store.

    Invoke it with context=DeskContext(customer_id=..., actor_id=...) and a thread_id in the config.
    seen_prompts, when given, collects the instructions each call was sent. reader replaces read_memory.
    """
    import config

    return create_agent(
        model=model if model is not None else config.get_chat_model(reasoning=False),
        tools=tools if tools is not None else [lookup_my_order, save_tool_for(tenant)],
        middleware=[profile_prompt(tenant, seen=seen_prompts, reader=reader)],
        context_schema=DeskContext,
        checkpointer=checkpointer,
        store=store,
    )


def thread_on_file(checkpointer: Any, thread_id: str) -> bool:
    """True while the checkpointer still holds a checkpoint for this thread, in any namespace."""
    return next(iter(checkpointer.list({"configurable": {"thread_id": thread_id}}, limit=1)), None) is not None


def forget_customer(
    store: BaseStore,
    checkpointer: Any,
    tenant: str,
    customer_id: str,
    thread_ids: list[str],
) -> dict:
    """Forget one customer completely: every item in their namespace, page by page until none is left,
    then every thread they own. Returns a receipt of what is gone and what is left, each read back from
    the store and the checkpointer after the delete, and the time."""
    ns = memory_namespace(tenant, customer_id)
    deleted = 0
    while True:
        page = store.search(ns, limit=PAGE)
        if not page:
            break
        for item in page:
            store.delete(item.namespace, item.key)
            deleted += 1
    for thread_id in thread_ids:
        checkpointer.delete_thread(thread_id)
    threads_left = [t for t in thread_ids if thread_on_file(checkpointer, t)]
    return {
        "tenant": tenant,
        "customer_id": customer_id,
        "store_items_deleted": deleted,
        "store_items_left": len(items_in(store, ns)),
        "threads_deleted": [t for t in thread_ids if t not in threads_left],
        "threads_left": threads_left,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
