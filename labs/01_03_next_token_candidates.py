# %% [markdown]
# Watch your model pick its next token.
#
# One call to Ollama's native /api/chat with logprobs switched on. For every
# token the model writes, Ollama hands back the token it picked and its top
# five candidates, each with a log probability. We turn each one into a
# percent and print them step by step. Then the same prompt at temperature 1
# with a fixed seed, its picks beside the first run's.

# %%
from pathlib import Path
import json
import math
import sys
import urllib.request

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

import config

PROMPT = (
    "A DataFlow customer writes: 'My CSV export has been stuck at 99% since this morning.' "
    "Reply in one short sentence."
)
TOP = 5
MAX_TOKENS = 16
SEED = 7
print("prompt", PROMPT)


def ollama(path: str, body: dict | None = None) -> dict:
    """GET (no body) or POST (a body) to the local Ollama server, JSON back."""
    url = config.OLLAMA_BASE_URL.rstrip("/").removesuffix("/v1") + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.loads(resp.read().decode("utf-8"))


def percent(logprob: float) -> float:
    """A log probability as a percent: 100 times e to the logprob."""
    return 100 * math.exp(logprob)


def pct_text(value: float) -> str:
    return f"{value:.4g}%" if value >= 0.001 else "<0.001%"


def next_token_run(temperature: float, seed: int | None = None) -> dict:
    """One reply, with the picked token and its top candidates at every step."""
    options = {"temperature": temperature, "num_predict": MAX_TOKENS}
    if seed is not None:
        options["seed"] = seed
    return ollama(
        "/api/chat",
        {
            "model": config.CHAT_MODEL,
            "messages": [{"role": "user", "content": PROMPT}],
            "stream": False,
            "think": False,
            "logprobs": True,
            "top_logprobs": TOP,
            "options": options,
        },
    )


# %%
version = ollama("/api/version").get("version")
cold = next_token_run(temperature=0)
print("model", cold["model"])
print("ollama_version", version)
print("reply_t0", cold["message"]["content"])
for i, step in enumerate(cold["logprobs"], start=1):
    cands = "  ".join(f"{c['token']!r} {pct_text(percent(c['logprob']))}" for c in step["top_logprobs"])
    print(f"step {i:2d} picked {step['token']!r:16} | {cands}")

# %%
# The same prompt at temperature 1. The seed makes this run repeat on your
# machine; another seed or another machine can pick differently.
warm = next_token_run(temperature=1, seed=SEED)
print("reply_t1_seed", SEED, warm["message"]["content"])
first_split = None
for i, (a, b) in enumerate(zip(cold["logprobs"], warm["logprobs"]), start=1):
    same = a["token"] == b["token"]
    if not same and first_split is None:
        first_split = i
    print(f"step {i:2d} t0 {a['token']!r:16} t1 {b['token']!r:16} {'same' if same else 'differs'}")
print("first_step_that_differs", first_split)
config.local_on_purpose("it reads the token candidates Ollama's own /api/chat returns with logprobs")
