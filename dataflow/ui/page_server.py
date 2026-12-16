"""Start the screen's page server, drive its pages in a real browser, stop it. The section's labs share this.

PageServer starts `streamlit run dataflow/ui/streamlit_desk.py` on a free port and always
stops it on the way out of its `with` block. The helpers below take a Playwright page and
read what a person sees on it. Screenshots go to dataflow/ui/screens/runs/, which git ignores.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "dataflow" / "ui" / "streamlit_desk.py"
SHOTS = ROOT / "dataflow" / "ui" / "screens" / "runs"
VIEW = {"width": 1280, "height": 1000}


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


def launch_streamlit(
    script: str | Path,
    port: int,
    extra_env: dict[str, str] | None = None,
) -> subprocess.Popen:
    script_path = Path(script)
    if not script_path.is_absolute():
        script_path = ROOT / script_path
    env = os.environ.copy()
    env["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"
    env["STREAMLIT_SERVER_HEADLESS"] = "true"
    if extra_env:
        env.update(extra_env)
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(script_path),
            "--server.headless",
            "true",
            "--server.port",
            str(port),
            "--server.address",
            "127.0.0.1",
            "--browser.gatherUsageStats",
            "false",
            # the file watcher walks every loaded module and logs a traceback for each one it cannot import
            "--server.fileWatcherType",
            "none",
        ],
        cwd=str(ROOT),
        env=env,
        # nobody reads the server log; a pipe that fills up freezes the server mid-page
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def wait_http(url: str, tries: int = 240) -> None:
    last = ""
    for _ in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
                last = str(resp.status)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            last = str(exc)
        time.sleep(0.5)
    raise RuntimeError("streamlit page never served at " + url + " last=" + last)


def stop_proc(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        # a venv's python.exe starts the real interpreter as a child: stop the whole tree
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


class PageServer:
    """`with PageServer(env) as server:` serves both pages at server.url and stops them on the way out, whatever happened."""

    def __init__(self, extra_env: dict[str, str] | None = None) -> None:
        self.extra_env = dict(extra_env or {})
        self.port = free_port()
        self.url = "http://127.0.0.1:" + str(self.port)
        self.proc: subprocess.Popen | None = None

    def start(self) -> "PageServer":
        self.proc = launch_streamlit(PAGE, self.port, extra_env=self.extra_env)
        wait_http(self.url)
        return self

    def stop(self) -> None:
        if self.proc is not None:
            stop_proc(self.proc)

    def restart(self) -> None:
        """Stop the server and start it again on the same port: what a deploy or a crash does."""
        self.stop()
        self.start()

    def __enter__(self) -> "PageServer":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.stop()
        print("page_server_stopped", self.proc is None or self.proc.poll() is not None, flush=True)


def open_page(browser: Any, url: str) -> Any:
    """A new browser context (its own cookies and session) on one page of the screen."""
    page = browser.new_context(viewport=VIEW).new_page()
    page.goto(url)
    page.locator("h1").first.wait_for(timeout=120_000)
    settle(page)
    return page


def settle(page: Any, quiet_ms: int = 1500, limit_s: float = 300) -> None:
    """Wait until Streamlit's running indicator has been gone for quiet_ms."""
    start = time.perf_counter()
    page.wait_for_timeout(400)
    quiet = None
    while time.perf_counter() - start < limit_s:
        if page.locator("[data-testid='stStatusWidget']").count():
            quiet = None
        else:
            quiet = quiet or time.perf_counter()
            if (time.perf_counter() - quiet) * 1000 >= quiet_ms:
                return
        page.wait_for_timeout(150)


def page_text(page: Any) -> str:
    for selector in ("[data-testid='stMain']", "[data-testid='stAppViewContainer']", "body"):
        found = page.locator(selector)
        if found.count():
            return found.first.inner_text(timeout=10_000)
    return ""


ICONS = {"smart_toy", "face", "check", "expand_more", "expand_less", "keyboard_arrow_down", "keyboard_arrow_up", "progress_activity", "The desk is working", "Done"}


def bubble(page: Any) -> str:
    """The desk's last chat bubble as a person reads it: no progress lines, sources or icon names."""
    messages = page.locator("[data-testid='stChatMessage']")
    if not messages.count():
        return ""
    lines = messages.last.inner_text().splitlines()
    keep = [ln for ln in lines if ln.strip() and ln.strip() not in ICONS]
    return "\n".join(ln for ln in keep if " done at " not in ln and not ln.startswith("Source: "))


def progress_lines(page: Any, question: str) -> list[str]:
    return [ln for ln in page_text(page).split(question, 1)[-1].splitlines() if " done at " in ln]


def ask(page: Any, text: str) -> float:
    """Type into the chat box and press Enter. Returns the moment it was sent."""
    box = page.get_by_placeholder("Ask the desk")
    box.fill(text)
    sent = time.perf_counter()
    box.press("Enter")
    return sent


def shot(page: Any, name: str) -> str:
    SHOTS.mkdir(parents=True, exist_ok=True)
    path = SHOTS / (name + ".png")
    page.screenshot(path=str(path), full_page=True)
    rel = path.relative_to(ROOT).as_posix()
    print("screenshot", rel, flush=True)
    return rel


def card(page: Any, ref: str) -> Any:
    """On the review page: the card that holds this reference."""
    return page.locator("div").filter(has_text=ref).filter(has=page.get_by_role("button", name="Approve")).last


def sign_in(page: Any, name: str) -> None:
    """Type the reviewer's name in the review page's sidebar."""
    box = page.get_by_label("Your name")
    box.fill(name)
    box.press("Enter")
    settle(page)
