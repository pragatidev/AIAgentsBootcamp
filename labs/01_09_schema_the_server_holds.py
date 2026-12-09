# %% [markdown]
# Let the server hold the shape.
#
# The structured output lab asked for JSON and checked it after. Here the
# same TicketClass goes to the server as a JSON schema, three ways: Ollama's
# native format setting, response_format on the OpenAI wire, and LangChain's
# with_structured_output. Each route prints the raw reply and whether it
# parsed. Then the break: a schema that leaves out the right label, so the
# reply comes back in a perfect shape and wrong.

# %%
from __future__ import annotations

from pathlib import Path
import json
import sys
import urllib.request
from typing import Literal

root = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(root))

from openai import OpenAI
from pydantic import BaseModel, ValidationError

import config


# The same fields as TicketClass in 01_08_structured_output_raw.py. Importing
# that file would run its model calls, so the class is declared again here.
class TicketClass(BaseModel):
    category: Literal["password", "vpn", "software", "access"]
    priority: Literal["low", "medium", "high"]
    user_id: str
    summary: str


TICKET = (
    "TC-1001 from user E-4101: I forgot my laptop password after the "
    "long weekend. Please reset it."
)
ASK = "Classify this TechCorp ticket.\n\nTicket:\n" + TICKET
SCHEMA = TicketClass.model_json_schema()
print("schema_required", SCHEMA["required"])


def report(route: str, raw: str, schema: type[BaseModel] = TicketClass) -> BaseModel | None:
    """Print the raw reply, whether it parsed into the class, and the parsed fields."""
    print(f"{route}_raw", raw)
    try:
        parsed = schema.model_validate_json(raw)
    except ValidationError as exc:
        print(f"{route}_parsed", False)
        print(f"{route}_error", str(exc).splitlines()[0])
        return None
    print(f"{route}_parsed", True)
    print(f"{route}_fields", parsed.model_dump())
    return parsed


def ollama_chat(schema: dict) -> dict:
    """One call to Ollama's native /api/chat with the schema in format."""
    url = config.OLLAMA_BASE_URL.rstrip("/").removesuffix("/v1") + "/api/chat"
    body = {
        "model": config.CHAT_MODEL,
        "messages": [{"role": "user", "content": ASK}],
        "stream": False,
        "think": False,
        "format": schema,
        "options": {"temperature": 0, "num_predict": 256},
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.loads(resp.read().decode("utf-8"))


# %%
# Route 1: Ollama's own endpoint, the schema in "format".
native = ollama_chat(SCHEMA)
report("native", native["message"]["content"])

# %%
# Route 2: the OpenAI wire to Ollama's /v1, the schema in response_format.
base = config.OLLAMA_BASE_URL.rstrip("/")
if not base.endswith("/v1"):
    base = base + "/v1"
client = OpenAI(base_url=base, api_key="ollama")
wire = client.chat.completions.create(
    model=config.CHAT_MODEL,
    messages=[{"role": "user", "content": ASK}],
    temperature=0,
    max_tokens=256,
    reasoning_effort="none",
    response_format={
        "type": "json_schema",
        "json_schema": {"name": "TicketClass", "schema": SCHEMA, "strict": True},
    },
)
report("openai_wire", wire.choices[0].message.content or "")

# %%
# Route 3: LangChain hands the class to whichever model your .env picks.
chat = config.get_chat_model(reasoning=False, num_predict=256)
structured = chat.with_structured_output(TicketClass, include_raw=True)
out = structured.invoke(ASK)
print("langchain_model", config.chat_model_id())
print("langchain_raw", out["raw"].content)
print("langchain_parsed", out["parsed"] is not None)
print("langchain_fields", out["parsed"].model_dump() if out["parsed"] is not None else None)
print("langchain_error", out["parsing_error"])


# %%
# BREAK: the right label for this ticket is "password", and this schema leaves
# it out. The server still holds the reply to the shape, so it parses, and the
# category is wrong. The check proves the shape, never the answer.
class NoPasswordTicket(BaseModel):
    category: Literal["vpn", "software", "access"]
    priority: Literal["low", "medium", "high"]
    user_id: str
    summary: str


broken = ollama_chat(NoPasswordTicket.model_json_schema())
parsed = report("break", broken["message"]["content"], NoPasswordTicket)
print("break_ticket", TICKET)
print("break_category", parsed.category if parsed else None)
config.local_on_purpose("its raw calls hand the schema to Ollama's own /api/chat and to Ollama's /v1; the LangChain cell uses your hosted model")
