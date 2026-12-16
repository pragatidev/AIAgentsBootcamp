# %% [markdown]
# The reviewer's page: approve a refund from a button, with your name on the ledger row.
#
# Run the pages by hand first: `streamlit run dataflow/ui/streamlit_desk.py`, park the DF-1001
# refund on the chat page, then open the same address with /review on the end in a second
# browser, type your name and press Approve. Then run this lab.
#
# When this works, two browsers play two people. The customer parks DF-1001; the reviewer's
# page lists it as a card and Approve writes one ledger row with "actor": "reviewer-1"; the
# customer presses "Check for an answer" and reads "Refund issued for order DF-1001. Amount:
# 49.0." Then a second refund parks, the page server stops and starts again, and the review
# page still lists it; Reject waits for a reason, and with "lamp was used" writes no row. A
# second review tab that still shows the card presses Approve: nothing is written, because the
# page reads the list again before any button acts. The break resumes without the run's
# context (DATAFLOW_UI_NO_REVIEWER=1): one row, and no name on it. Screenshots go to
# dataflow/ui/screens/runs/; the page server always stops.
#
# Run this one from the terminal: `python labs/14_02_02_approval_screen.py`.
# no-twin: the Playwright sync API refuses to start inside a Jupyter kernel, which already runs an event loop.

# %%
from pathlib import Path
import json
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

import config
from playwright.sync_api import sync_playwright

from dataflow.ui.page_server import PageServer, ask, bubble, card, open_page, page_text, settle, shot, sign_in

REFUND = "Please refund order DF-1001, the lamp is unused"
work = Path(tempfile.mkdtemp(prefix="screen-lab-"))
LEDGER = work / "refunds.jsonl"
STORE_ENV = {"DATAFLOW_SQLITE_PATH": str(work / "screen.sqlite"), "DATAFLOW_REFUNDS_PATH": str(LEDGER)}
print("model", config.chat_model_id())
print("store", STORE_ENV["DATAFLOW_SQLITE_PATH"])


def rows() -> list:
    return [json.loads(x) for x in LEDGER.read_text(encoding="utf-8").splitlines() if x.strip()] if LEDGER.is_file() else []


def park(browser, url: str):
    """The customer asks for the refund. Returns their page and the reference they were given."""
    page = open_page(browser, url)
    sent = ask(page, REFUND)
    page.get_by_text("A person is reviewing this refund").first.wait_for(timeout=240_000)
    seconds = time.perf_counter() - sent
    settle(page)
    said = bubble(page)
    print(f"{seconds:>5.1f} s  the customer reads: {said}")
    return page, said.rsplit("reference is ", 1)[-1].rstrip(".")


def reviewer(browser, url: str, name: str):
    page = open_page(browser, url + "/review")
    sign_in(page, name)
    return page


def press(review, ref: str, button: str) -> None:
    sent = time.perf_counter()
    card(review, ref).get_by_role("button", name=button).click()
    settle(review, 2500)
    print(f"{time.perf_counter() - sent:>5.1f} s  {button} pressed; the reviewer reads: {[ln for ln in page_text(review).splitlines() if ref in ln]}")


def waiting(review) -> str:
    return next((ln for ln in page_text(review).splitlines() if ln.endswith(" waiting")), "")


# %%
print("cell", "approve_with_a_name")
with sync_playwright() as player:
    browser = player.chromium.launch(headless=True)
    with PageServer(STORE_ENV) as server:
        customer, ref = park(browser, server.url)
        review = reviewer(browser, server.url, "reviewer-1")
        print("review_page", waiting(review))
        print("card", [ln for ln in page_text(review).splitlines() if ln.startswith(("Customer wrote", "Policy the desk found", "Approve this refund"))])
        shot(review, "14_02_02_card")
        press(review, ref, "Approve")
        shot(review, "14_02_02_approved")
        print("ledger_rows", rows())
        customer.get_by_role("button", name="Check for an answer").click()
        settle(customer)
        print("the customer reads:", bubble(customer))
        shot(customer, "14_02_02_customer_answer")
    browser.close()

# %%
print("cell", "restart_reject_and_a_stale_tab")
before = len(rows())
with sync_playwright() as player:
    browser = player.chromium.launch(headless=True)
    with PageServer(STORE_ENV) as server:
        customer, ref = park(browser, server.url)
        server.restart()
        print("page_server_restarted", server.url)
        first = reviewer(browser, server.url, "reviewer-1")
        second = reviewer(browser, server.url, "reviewer-2")
        print("after_restart", waiting(first), [ln for ln in page_text(first).splitlines() if ref in ln])
        shot(first, "14_02_02_after_restart")
        print("reject_disabled_without_a_reason", card(first, ref).get_by_role("button", name="Reject").is_disabled())
        box = card(first, ref).get_by_label("Reason (needed to reject)")
        box.fill("lamp was used")
        box.press("Enter")
        settle(first)
        press(first, ref, "Reject")
        print("new_ledger_rows_after_reject", len(rows()) - before)
        print("second_tab_still_shows_the_card", card(second, ref).count())
        press(second, ref, "Approve")
        shot(second, "14_02_02_stale_tab")
        print("new_ledger_rows_after_the_stale_approve", len(rows()) - before)
    browser.close()

# %%
print("cell", "BREAK the resume carries no run context (DATAFLOW_UI_NO_REVIEWER=1)")
before = len(rows())
with sync_playwright() as player:
    browser = player.chromium.launch(headless=True)
    with PageServer({**STORE_ENV, "DATAFLOW_UI_NO_REVIEWER": "1"}) as server:
        customer, ref = park(browser, server.url)
        press(reviewer(browser, server.url, "reviewer-1"), ref, "Approve")
    browser.close()
print("new_ledger_rows", rows()[before:])
print("fix", "unset DATAFLOW_UI_NO_REVIEWER: decide() passes context=DeskContext(actor_id=reviewer), and the row says who approved it")
