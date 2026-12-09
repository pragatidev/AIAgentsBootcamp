# %% [markdown]
# The same call on your own hosted key.
#
# The first raw call went to Ollama. This is the same prompt on Anthropic,
# with the key and model id you set in .env: one raw Messages API call through
# the Anthropic SDK, then the same prompt through config.get_chat_model(),
# then Ollama's numbers for the same call beside them. With no key, the file
# says it skipped and why, and stops cleanly.

# %%
from pathlib import Path
import os
import sys

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

import anthropic
from openai import OpenAI

import config

PROMPT = "Reply with one short sentence: what is an AI agent?"
MODEL = config.ANTHROPIC_CHAT_MODEL
HAS_KEY = bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())
READY = HAS_KEY and bool(MODEL)
print("prompt", PROMPT)
if not HAS_KEY:
    print("hosted skipped: ANTHROPIC_API_KEY is not set in .env, so there is nothing to call. A missing key is not an error.")
elif not MODEL:
    print("hosted skipped: ANTHROPIC_API_KEY is set but ANTHROPIC_CHAT_MODEL is empty. Copy the exact id from Anthropic's models page into .env.")

# %%
# The raw call. thinking "disabled" is what config.py sends Haiku 5.5 when a
# lab asks for reasoning=False. Some Claude models refuse it (config.py's
# table names them); for those, the call goes again with no thinking field.
if READY:
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    ask = {"model": MODEL, "max_tokens": 256, "messages": [{"role": "user", "content": PROMPT}]}
    try:
        msg = client.messages.create(thinking={"type": "disabled"}, **ask)
    except anthropic.BadRequestError as exc:
        if "thinking" not in str(exc):
            raise
        print("raw_note", f"{MODEL} refused thinking disabled, so the call goes again with no thinking field")
        msg = client.messages.create(**ask)
    raw_usage = msg.usage
    print("raw_model", msg.model)
    print("raw_text", "".join(b.text for b in msg.content if b.type == "text"))
    print("raw_blocks", [b.type for b in msg.content])
    print("raw_stop_reason", msg.stop_reason)
    print("raw_usage", raw_usage.model_dump(exclude_none=True))

# %%
# The same prompt through the course's chooser. It picks Anthropic when that
# key and model id are set and no OpenAI pair is (config.py checks OpenAI first).
if READY:
    chat = config.get_chat_model(reasoning=False, num_predict=64)
    lc = chat.invoke(PROMPT)
    lc_usage = getattr(lc, "usage_metadata", None) or {}
    print("lc_provider", (config.hosted_choice() or ("local", config.CHAT_MODEL))[0])
    print("lc_model", config.chat_model_id())
    print("lc_text", lc.content)
    print("lc_usage", lc_usage)

# %%
# Ollama's names for the same three numbers, from the first raw call's code.
# If nothing answers at OLLAMA_BASE_URL, its column says so.
if READY:
    base = config.OLLAMA_BASE_URL.rstrip("/")
    base = base if base.endswith("/v1") else base + "/v1"
    try:
        local = OpenAI(base_url=base, api_key="ollama", max_retries=0).chat.completions.create(
            model=config.CHAT_MODEL,
            messages=[{"role": "user", "content": PROMPT}],
            temperature=0,
            max_tokens=256,
            reasoning_effort="none",
        )
        ollama_usage = local.usage.model_dump() if local.usage else {}
        print("ollama_model", local.model)
        print("ollama_usage", ollama_usage)
    except Exception as exc:  # noqa: BLE001  (any failure to reach the local server)
        ollama_usage = {}
        print("ollama_skipped", f"nothing answered at {config.OLLAMA_BASE_URL}: {type(exc).__name__}")

    def cell(usage: dict, key: str) -> str:
        return f"{key}={usage[key]}" if key in usage else "-"

    raw = raw_usage.model_dump()
    rows = [
        ("prompt in", cell(raw, "input_tokens"), cell(lc_usage, "input_tokens"), cell(ollama_usage, "prompt_tokens")),
        ("reply out", cell(raw, "output_tokens"), cell(lc_usage, "output_tokens"), cell(ollama_usage, "completion_tokens")),
        ("total", "- (add the two)", cell(lc_usage, "total_tokens"), cell(ollama_usage, "total_tokens")),
    ]
    print(f"{'number':10} | {'Anthropic raw':26} | {'LangChain':22} | Ollama /v1")
    for name, a, b, c in rows:
        print(f"{name:10} | {a:26} | {b:22} | {c}")
