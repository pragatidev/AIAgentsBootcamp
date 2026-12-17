# %%
"""Lab 6.2: thread memory and a store on the create_agent desk.

What we build: the DataFlow desk from the LangChain section, on create_agent, given two kinds of
memory. checkpointer= gives it threads: the conversation a customer comes back to. store= gives it
what lasts across threads: the customer's file. You type memory_ns, the namespace built by code from
the deployment's tenant and the customer the request envelope names, and save_contact_preference,
the one write the model may ask for, typed to email or call. Then four asks: a customer states a
preference and asks about an order; on the same thread, what they asked first; a brand new thread
from the same customer; and another customer.

What you learn: which drawer holds what. The thread holds the conversation; the store holds the fact,
under a namespace with the tenant and the customer in it, and the desk reads it into its instructions
before every call. The namespace comes from the envelope, never from the model's text, so one
customer's memory stays out of another's.

What will be true on your screen: for each ask, the tools on the thread and the reply, and the end of
the instructions that call was sent; after the first ask, the store's one item and its namespace;
the second ask answering from the thread; the new thread's instructions ending "Saved preference:
contact by email."; the other customer's without it, and store_c None. One run on one day: if the
model does not call the save tool, the screen says so, and the test shows the write with a scripted
model.
Run python -m pytest tests/test_lab_04_02.py -q to test your memory_ns and save_contact_preference.
"""

from pathlib import Path
from typing import Literal
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langchain.tools import ToolRuntime, tool
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

import config
from dataflow.envelope import DeskContext
from dataflow.memory.desk import build_memory_desk, remember
from dataflow.tools.orders import lookup_order

# The deployment's tenant: one company's desk. It never comes from a ticket.
TENANT = "dataflow"


# %%
# TYPE THIS: memory_ns and save_contact_preference. Their finished copies are in dataflow/memory/desk.py.
def memory_ns(customer_id: str) -> tuple[str, ...]:
    """The customer's drawer: the tenant first, then the customer."""
    return ("tenants", TENANT, "customers", str(customer_id))


# BREAK: give the tool a customer_id argument, customer_id: str, and build the namespace from it,
# memory_ns(customer_id), instead of from runtime.context. The model now chooses whose drawer it writes:
# a ticket that names another customer's id can write into that customer's file. Put it back.
@tool
def save_contact_preference(channel: Literal["email", "call"], runtime: ToolRuntime[DeskContext]) -> str:
    """Save the customer's stated contact channel, email or call. Only when the customer clearly asks for it."""
    if channel not in ("email", "call"):
        return f"refused: {channel!r} is not email or call"
    remember(runtime.store, memory_ns(runtime.context.customer_id), "contact_channel", channel, source="stated by the customer")
    return "saved contact_channel=" + channel


# %%
saver = InMemorySaver()
store = InMemoryStore()
seen: list[str] = []
desk = build_memory_desk(
    config.get_chat_model(reasoning=False),
    checkpointer=saver,
    store=store,
    tenant=TENANT,
    tools=[lookup_order, save_contact_preference],
    seen_prompts=seen,
)
print("model", config.chat_model_id(), "tenant", TENANT)


def ask(thread: str, customer: str, text: str) -> list:
    seen.clear()
    out = desk.invoke(
        {"messages": [HumanMessage(content=text)]},
        {"configurable": {"thread_id": thread}},
        context=DeskContext(customer_id=customer, actor_id=customer),
    )
    messages = out["messages"]
    print("thread", thread, "customer", customer)
    print("  ask", text)
    print("  messages_on_thread", len(messages), "tools_on_thread", [c["name"] for m in messages for c in (getattr(m, "tool_calls", None) or [])])
    print("  instructions_end", repr(seen[-1][-45:]) if seen else None)
    print("  reply", str(messages[-1].content).strip().replace("\n", " ")[:300])
    return messages


# %%
# Ask 1: the customer states a preference and asks about an order.
ask("ticket-A", "C-2001", "Please always email me, never call. Where is order DF-1001?")
items = store.search(("tenants", TENANT), limit=20)
print("store_items", [(item.namespace, item.key, item.value["value"], item.value["source"]) for item in items])
if not items:
    print("store_items_note the model did not call save_contact_preference on this run")

# %%
# Ask 2: the same thread. The checkpointer kept the conversation.
ask("ticket-A", "C-2001", "What was the first thing I asked you in this conversation?")

# %%
# Ask 3: a brand new thread from the same customer. The thread is empty; the store is not.
ask("ticket-B", "C-2001", "Has the refund for DF-1001 gone through?")

# %%
# Ask 4: another customer on the same desk. (They name no order: lookup_order, the LangChain section's tool,
# is not scoped to the caller, and the window log lab shows the scoped one.)
ask("ticket-C", "C-2099", "Has my refund gone through?")
print("store_c", store.get(memory_ns("C-2099"), "contact_channel"))
print("threads", sorted({c.config["configurable"]["thread_id"] for c in saver.list(None)}))
