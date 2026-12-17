# %%
"""Lab 5.6, third file: clear old tool results instead of folding.

What we build: the DataFlow order desk on create_agent, the kind of desk you built in the LangChain
section, with the order lookup as its one tool. One thread, six questions: four orders, then the
first order again twice, its status, which the desk's own earlier reply already said, and its price,
which only the lookup's result held. The thread runs twice: as it is, and with
ContextEditingMiddleware and ClearToolUsesEdit, which, once the window passes a trigger, swaps every
old tool result for the placeholder [cleared] and keeps the newest. You type cleared_in, the count
of cleared tool results in one window.

What you learn: clearing trims the window without writing anything, so unlike a fold it invents
nothing; what it drops is whatever only a tool result said, so the desk has to look it up again or
answer without it; and it changes the window the model is sent, never the thread the checkpointer
keeps.

What will be true on your screen: for each run, one line per question with the tools it called and
the reply; then last_call_tokens (an approximate count), cleared_results in the last window, and
thread_messages with thread_cleared_results 0; then, for the price question, whether the desk
called the lookup again and whether its reply holds the price on disk. One run on one day: the model
decides whether to look again, and the screen says what it did.
Run python -m pytest tests/test_lab_03_10.py -q to test your cleared_in.
"""

from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from langchain.agents import create_agent
from langchain.agents.middleware import ContextEditingMiddleware, ModelRequest, wrap_model_call
from langchain.agents.middleware.context_editing import DEFAULT_TOOL_PLACEHOLDER, ClearToolUsesEdit
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately
from langgraph.checkpoint.memory import InMemorySaver

import config
from dataflow.tools.orders import lookup_order, lookup_order_by_id

SYSTEM = (
    "You are the DataFlow support desk. When the customer names an order id like DF-1001, call lookup_order. "
    "Answer only what was asked, in one short sentence."
)
QUESTIONS = [
    "Where is order DF-1001?",
    "And order DF-1002?",
    "What about DF-1003?",
    "Check DF-1004 for me.",
    "Remind me: what was the status of DF-1001, the first order I asked about?",
    "How much did DF-1001 cost?",
]
# The price on disk, read from dataflow/data/orders.json, so the check is the file's, not ours.
PRICE = lookup_order_by_id("DF-1001")["amount"]
# Clear once the window passes TRIGGER tokens (the middleware's approximate count), keeping the newest KEEP results.
# BREAK: set TRIGGER = 100_000 and run. Nothing is cleared; the two windows differ only by the model's words. Put 300 back.
TRIGGER = 300
KEEP = 1


# %%
# TYPE THIS: cleared_in.
def cleared_in(window: list) -> int:
    """How many tool results in one window were cleared: their text is the placeholder."""
    return sum(1 for m in window if isinstance(m, ToolMessage) and m.content == DEFAULT_TOOL_PLACEHOLDER)


# %%
windows: list[list] = []


@wrap_model_call
def record_window(request: ModelRequest, handler):
    """Keep a copy of what this call sends, after every edit above it in the list has run."""
    windows.append(list(request.messages))
    return handler(request)


def has_price(text: str) -> bool:
    return bool(re.search(rf"(?<![\d.]){int(PRICE)}(?:\.0+)?(?!\d)", text or ""))


def run(name: str, middleware: list) -> dict:
    desk = create_agent(
        config.get_chat_model(reasoning=False),
        tools=[lookup_order],
        system_prompt=SYSTEM,
        middleware=[*middleware, record_window],
        checkpointer=InMemorySaver(),
    )
    windows.clear()
    cfg = {"configurable": {"thread_id": name}}
    seen, tools, reply = 0, [], ""
    print("run", name)
    for n, question in enumerate(QUESTIONS, start=1):
        out = desk.invoke({"messages": [HumanMessage(content=question)]}, cfg)
        new = out["messages"][seen:]
        seen = len(out["messages"])
        tools = [call["name"] for m in new for call in (getattr(m, "tool_calls", None) or [])]
        reply = str(new[-1].content).strip().replace("\n", " ")
        print("ask", n, question, "tools", tools, "reply", reply[:200])
    thread = out["messages"]
    report = {
        "last_call_tokens": count_tokens_approximately(windows[-1]),
        "cleared_results": cleared_in(windows[-1]),
        "thread_messages": len(thread),
        "thread_cleared_results": cleared_in(thread),
        "price_question_called_lookup": "lookup_order" in tools,
        "price_reply_has_price": has_price(reply),
    }
    for key, value in report.items():
        print(key, value)
    return report


# %%
print("model", config.chat_model_id(), "trigger", TRIGGER, "keep", KEEP, "price_on_disk", PRICE)
plain = run("plain", [])

# %%
cleared = run("clear_old_tool_results", [ContextEditingMiddleware(edits=[ClearToolUsesEdit(trigger=TRIGGER, keep=KEEP)])])
print("window_smaller", cleared["last_call_tokens"] < plain["last_call_tokens"])
