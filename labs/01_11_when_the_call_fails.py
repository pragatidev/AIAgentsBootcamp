# %% [markdown]
# When the call itself fails.
#
# A raw call can fail before any answer exists. This file makes four of those
# failures happen on purpose: nothing listening, a reply slower than the
# timeout, a key that is not a key, and too many requests. Cases 1, 2 and 4
# use the OpenAI SDK the first raw call used; case 3 uses Anthropic's own SDK,
# the one your Anthropic key goes through. Each case prints the exception's
# class, the status code when there is one, the first line of its message, the
# seconds it took, and the right move. A retry is for some of these, never for a bad
# key.

# %%
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import socket
import sys
import threading
import time
import urllib.request

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

import anthropic
import openai
from openai import OpenAI

import config

PROMPT = "Reply with one short sentence: what is an AI agent?"
SLOW_PROMPT = "Write three paragraphs on how a support desk answers a ticket."
TIMEOUT_S = 1.0
# The key below is not a key, so Anthropic refuses the call before any model runs.
HOSTED_MODEL = "claude-haiku-5-5"
NOT_A_KEY = "not-a-real-key"


def ollama_v1() -> str:
    base = config.OLLAMA_BASE_URL.rstrip("/")
    return base if base.endswith("/v1") else base + "/v1"


def show(case: str, call, move: str, needs_internet: bool = False) -> None:
    """Run one call, print what failed (or what came back), how long it took, and the right move."""
    start = time.perf_counter()
    try:
        reply = call()
        print(f"{case}_result", "reply", repr(reply))
    except (openai.APIConnectionError, anthropic.APIConnectionError) as exc:
        if needs_internet:
            print(f"{case}_skipped", "no connection to the hosted endpoint:", type(exc).__name__)
            return
        print(f"{case}_result", type(exc).__name__)
        print(f"{case}_status", None)
        print(f"{case}_message", str(exc).splitlines()[0][:200])
    except (openai.APIError, anthropic.APIError) as exc:
        print(f"{case}_result", type(exc).__name__)
        print(f"{case}_status", getattr(exc, "status_code", None))
        print(f"{case}_message", str(exc).splitlines()[0][:200])
    print(f"{case}_seconds", round(time.perf_counter() - start, 2))
    print(f"{case}_move", move)


def ask(client: OpenAI, prompt: str = PROMPT, max_tokens: int = 64, model: str | None = None) -> str:
    resp = client.chat.completions.create(
        model=model or config.CHAT_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        max_tokens=max_tokens,
        reasoning_effort="none",
    )
    return resp.choices[0].message.content or ""


# %%
# Case 1: nothing is listening. Ask the system for a free port, close it, and
# call it. max_retries=0 so you see the first failure, not the SDK's retries.
with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    dead_port = probe.getsockname()[1]
dead = OpenAI(base_url=f"http://127.0.0.1:{dead_port}/v1", api_key="ollama", max_retries=0)
show("nothing_listening", lambda: ask(dead),
     "start the server or fix the URL; retrying a dead address only waits longer")

# %%
# Case 2: your real Ollama, with a timeout far shorter than this reply takes.
# The short limit is on waiting for the reply; connecting keeps ten seconds, so
# a slow first connect to "localhost" is not what times out.
hurried = OpenAI(base_url=ollama_v1(), api_key="ollama", max_retries=0,
                 timeout=openai.Timeout(TIMEOUT_S, connect=10.0))
show("too_slow", lambda: ask(hurried, SLOW_PROMPT, max_tokens=400),
     "give it a longer timeout, or retry once if the server was only busy")

# %%
# Case 3: Anthropic's API with a key that is not a key. Needs the internet;
# with no connection it says it skipped.
refused = anthropic.Anthropic(api_key=NOT_A_KEY, max_retries=0, timeout=30)


def ask_anthropic() -> str:
    msg = refused.messages.create(model=HOSTED_MODEL, max_tokens=64, messages=[{"role": "user", "content": PROMPT}])
    return "".join(b.text for b in msg.content if b.type == "text")


show("bad_key", ask_anthropic,
     "never retry: fix the key in .env; the same key fails the same way every time", needs_internet=True)


# %%
# Case 4: too many requests. This is a stand-in server that starts on your own
# machine: for each new round it answers 429 with Retry-After once, then
# passes the call on to your Ollama. The stand-in counts every attempt.
class StandIn(BaseHTTPRequestHandler):
    attempts = 0
    refuse_next = True

    def do_POST(self) -> None:  # noqa: N802
        StandIn.attempts += 1
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if StandIn.refuse_next:
            StandIn.refuse_next = False
            out = json.dumps({"error": {"message": "stand-in: too many requests, try again in 1 second",
                                        "type": "rate_limit_error"}}).encode("utf-8")
            self.send_response(429)
            self.send_header("Retry-After", "1")
        else:
            req = urllib.request.Request(ollama_v1() + "/chat/completions", data=body,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=600) as resp:
                out = resp.read()
            self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args) -> None:
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
threading.Thread(target=server.serve_forever, daemon=True).start()
stand_in_url = f"http://127.0.0.1:{server.server_address[1]}/v1"
print("stand_in", stand_in_url)

# 4a: the SDK's own retry. max_retries=2 is its default; it reads Retry-After.
sdk_retry = OpenAI(base_url=stand_in_url, api_key="ollama", max_retries=2)
show("rate_limit_sdk_retry", lambda: ask(sdk_retry), "retry after the wait the server names; the SDK does it for you")
print("rate_limit_sdk_retry_attempts", StandIn.attempts)

# %%
# 4b: the same with the SDK's retry off and our one retry written out.
StandIn.attempts, StandIn.refuse_next = 0, True
own = OpenAI(base_url=stand_in_url, api_key="ollama", max_retries=0)


def ask_with_one_retry() -> str:
    try:
        return ask(own)
    except openai.RateLimitError as exc:
        wait = float(exc.response.headers.get("retry-after", "2"))
        print("own_retry_first_try", type(exc).__name__, exc.status_code, "waiting", wait, "s")
        time.sleep(wait)
        return ask(own)


show("rate_limit_own_retry", ask_with_one_retry, "one retry after Retry-After, then stop and report")
print("rate_limit_own_retry_attempts", StandIn.attempts)
server.shutdown()
config.local_on_purpose("its raw calls speak the OpenAI wire to Ollama's /v1 and to a stand-in server on your machine")
