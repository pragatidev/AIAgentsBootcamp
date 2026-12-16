# %% [markdown]
# Stream the DataFlow desk into a Streamlit chat page, in a real browser.
#
# Run the page by hand first: `streamlit run dataflow/ui/streamlit_desk.py`, open the
# address it prints, ask "What is your return window?" and watch it work. Then run this lab.
#
# When this works, the lab starts the page server, asks the same question in Chromium, and
# prints each progress line (route, retrieve, grade) with the second it appeared, then the
# bubble growing as the generate node writes, then the sources. The break runs the same
# question with DATAFLOW_UI_ALL_TOKENS=1, and the grader's JSON types itself into the
# customer's bubble before the answer. Screenshots go to dataflow/ui/screens/runs/, which
# git ignores. The page server is stopped at the end of each run, whatever happens.
#
# Run this one from the terminal: `python labs/14_01_03_stream_streamlit.py`.
# no-twin: the Playwright sync API refuses to start inside a Jupyter kernel, which already runs an event loop.

# %%
from pathlib import Path
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

import config
from playwright.sync_api import sync_playwright

from dataflow.tools.retrieve import get_index
from dataflow.ui.page_server import PageServer, ask, bubble, open_page, page_text, progress_lines, settle, shot

QUESTION = "What is your return window?"
work = Path(tempfile.mkdtemp(prefix="screen-lab-"))
STORE_ENV = {"DATAFLOW_SQLITE_PATH": str(work / "screen.sqlite"), "DATAFLOW_REFUNDS_PATH": str(work / "refunds.jsonl")}
print("model", config.chat_model_id())
print("store", STORE_ENV["DATAFLOW_SQLITE_PATH"])

# The desk builds the "all" index on its first question. On a fresh clone that takes longer
# than the stream below, so it is built here first and nothing times it.
print("warm", "the all index first, so no timed run below includes building it")
embeddings = config.get_embeddings()
try:
    get_index(embeddings, scope="all")
except Exception as exc:
    why = " ".join(str(exc).split())[:200]
    refused = "refused" in why.lower() or "connect" in why.lower()
    print("embedder_refused" if refused else "index_build_failed", getattr(embeddings, "model", ""), type(exc).__name__, why)
    raise SystemExit(1)


def watch(page, label: str) -> None:
    """Ask the question and print what a person sees, with the second each thing appeared."""
    sent = ask(page, QUESTION)
    seen, chars, mid = 0, 0, False
    while time.perf_counter() - sent < 300:
        now = round(time.perf_counter() - sent, 1)
        lines = progress_lines(page, QUESTION)
        for line in lines[seen:]:
            print(f"{now:>5} s  progress  {line}")
        seen = max(seen, len(lines))
        text = bubble(page)
        if len(text) != chars:
            print(f"{now:>5} s  bubble    {len(text)} characters")
            chars = len(text)
            if not mid:
                shot(page, label + "_mid_stream")
                mid = True
        if "Source: " in page_text(page) and not page.locator("[data-testid='stStatusWidget']").count():
            break
        page.wait_for_timeout(100)
    settle(page)
    page.locator("[data-testid='stExpander'] summary").last.click()  # open the finished status, as a person would
    page.wait_for_timeout(500)
    print("steps", progress_lines(page, QUESTION))
    shot(page, label + "_answer")
    print("bubble", repr(bubble(page)[:400]))
    print("sources", [ln for ln in page_text(page).splitlines() if ln.startswith("Source: ")])


# %%
print("cell", "stream_in_the_browser")
with sync_playwright() as player:
    browser = player.chromium.launch(headless=True)
    with PageServer(STORE_ENV) as server:
        print("page", server.url)
        watch(open_page(browser, server.url), "14_01_03")
    browser.close()

# %%
print("cell", "BREAK every node's tokens reach the bubble (DATAFLOW_UI_ALL_TOKENS=1)")
with sync_playwright() as player:
    browser = player.chromium.launch(headless=True)
    with PageServer({**STORE_ENV, "DATAFLOW_UI_ALL_TOKENS": "1"}) as server:
        watch(open_page(browser, server.url), "14_01_03_break")
    browser.close()
print("fix", "unset DATAFLOW_UI_ALL_TOKENS: only the writer nodes (generate, answer) feed the bubble")
