# %% [markdown]
# A refund parks from the chat page, and the page tells the customer the truth.
#
# Run the page by hand first: `streamlit run dataflow/ui/streamlit_desk.py`, ask for the
# DF-1001 refund, read the line the page gives you, then reload. Then run this lab.
#
# When this works, the lab asks for the refund in Chromium and prints what the customer reads
# ("A person is reviewing this refund. Your reference is ticket-..."), never the reviewer's
# question, and no Approve button. It reloads the page and a second tab opens the same
# address: both still say the reference is waiting, because the park lives in the checkpointer
# file, not the page. Then it reads the thread from that file and prints `parked True` and the
# refund rows, 0. The break keeps the park in the browser session's memory
# (DATAFLOW_UI_SESSION_SAVER=1): after the reload the page has no record of it, and neither
# has the file. Screenshots go to dataflow/ui/screens/runs/; the page server always stops.
#
# Run this one from the terminal: `python labs/14_01_04_tool_and_park_cards.py`.
# no-twin: the Playwright sync API refuses to start inside a Jupyter kernel, which already runs an event loop.

# %%
from pathlib import Path
import os
import sqlite3
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

import config
from langgraph.checkpoint.sqlite import SqliteSaver
from playwright.sync_api import sync_playwright

from dataflow.ui.desk_core import refund_desk, ticket_status
from dataflow.ui.page_server import PageServer, ask, bubble, open_page, page_text, settle, shot

REFUND = "Please refund order DF-1001, the lamp is unused"
work = Path(tempfile.mkdtemp(prefix="screen-lab-"))
STORE = work / "screen.sqlite"
LEDGER = work / "refunds.jsonl"
STORE_ENV = {"DATAFLOW_SQLITE_PATH": str(STORE), "DATAFLOW_REFUNDS_PATH": str(LEDGER)}
os.environ.update(STORE_ENV)
print("model", config.chat_model_id())
print("store", STORE)


def refund_rows() -> int:
    return len([x for x in LEDGER.read_text(encoding="utf-8").splitlines() if x.strip()]) if LEDGER.is_file() else 0


def park_and_reload(browser, url: str, label: str) -> str:
    """Ask for the refund, print what the customer reads, then reload and open a second tab."""
    page = open_page(browser, url)
    sent = ask(page, REFUND)
    page.get_by_text("A person is reviewing this refund").first.wait_for(timeout=240_000)
    print(f"{time.perf_counter() - sent:>5.1f} s  the customer reads: {bubble(page)}")
    settle(page)
    shot(page, label + "_waiting")
    print("reviewers_question_on_the_page", "Approve this refund" in page_text(page))
    print("approve_buttons_on_the_page", page.get_by_role("button", name="Approve").count())
    address = page.url.replace(url, "")
    print("address", address)
    ref = address.split("ref=", 1)[-1]
    page.reload()
    page.locator("h1").first.wait_for(timeout=60_000)
    settle(page)
    shot(page, label + "_after_reload")
    print("after_reload", [ln for ln in page_text(page).splitlines() if ref in ln])
    second = open_page(browser, url + address)
    print("second_tab", [ln for ln in page_text(second).splitlines() if ref in ln])
    return ref


def read_the_file(ref: str) -> None:
    conn = sqlite3.connect(str(STORE), check_same_thread=False)
    try:
        status = ticket_status(refund_desk(SqliteSaver(conn)), ref)
    finally:
        conn.close()
    print("checkpointer_file", ref, "parked", status["state"] == "waiting", "state", status["state"])
    print("refund_rows", refund_rows())


# %%
print("cell", "park_from_the_chat_page")
with sync_playwright() as player:
    browser = player.chromium.launch(headless=True)
    with PageServer(STORE_ENV) as server:
        ref = park_and_reload(browser, server.url, "14_01_04")
    browser.close()
read_the_file(ref)

# %%
print("cell", "BREAK the park lives in the browser session (DATAFLOW_UI_SESSION_SAVER=1)")
with sync_playwright() as player:
    browser = player.chromium.launch(headless=True)
    with PageServer({**STORE_ENV, "DATAFLOW_UI_SESSION_SAVER": "1"}) as server:
        ref = park_and_reload(browser, server.url, "14_01_04_break")
    browser.close()
read_the_file(ref)
print("fix", "unset DATAFLOW_UI_SESSION_SAVER: the refund desk parks in the checkpointer file both pages share")
