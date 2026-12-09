"""Lab 01.09, the schema the server holds. Saved replies stand in for Ollama and the model; nothing is sent."""

import io
import json
import runpy
import urllib.request
from pathlib import Path
from typing import get_args

import openai
import pytest
from langchain_core.messages import AIMessage
from openai.types.chat import ChatCompletion

import config

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "labs" / "01_09_schema_the_server_holds.py"
SAVED = json.loads((ROOT / "tests" / "fixtures" / "server_schema_01_09.json").read_text(encoding="utf-8"))


@pytest.fixture
def served(monkeypatch):
    """Ollama's /api/chat, the OpenAI wire and get_chat_model, each answering from the saved replies."""
    sent = {"native": [], "wire": [], "structured": []}

    def fake_urlopen(req, timeout=None):
        body = json.loads(req.data.decode("utf-8"))
        sent["native"].append(body)
        reply = SAVED["break"] if body["format"]["title"] == "NoPasswordTicket" else SAVED["native"]
        return io.BytesIO(json.dumps(reply).encode("utf-8"))

    class FakeCompletions:
        def create(self, **kw):
            sent["wire"].append(kw)
            return ChatCompletion.model_validate(SAVED["openai_wire"])

    class FakeOpenAI:
        def __init__(self, **kw):
            self.chat = type("Chat", (), {"completions": FakeCompletions()})()

    class FakeStructured:
        def __init__(self, schema):
            self.schema = schema

        def invoke(self, text):
            raw = SAVED["native"]["message"]["content"]
            parsed = self.schema.model_validate_json(raw)
            return {"raw": AIMessage(content=raw), "parsed": parsed, "parsing_error": None}

    class FakeChat:
        def with_structured_output(self, schema, include_raw=False):
            sent["structured"].append((schema, include_raw))
            return FakeStructured(schema)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(config, "get_chat_model", lambda **kw: FakeChat())
    return sent


def test_every_saved_reply_parses_into_its_class(served):
    ns = runpy.run_path(str(LAB), run_name="__main__")
    ticket, no_password = ns["TicketClass"], ns["NoPasswordTicket"]
    ticket.model_validate_json(SAVED["native"]["message"]["content"])
    ticket.model_validate_json(SAVED["openai_wire"]["choices"][0]["message"]["content"])
    broken = no_password.model_validate_json(SAVED["break"]["message"]["content"])
    assert broken.category != "password"


def test_the_schema_the_lab_sends_names_every_required_field(served):
    ns = runpy.run_path(str(LAB), run_name="__main__")
    fields = set(ns["TicketClass"].model_fields)
    first, second = served["native"]
    assert set(first["format"]["required"]) == fields
    assert first["think"] is False and first["options"]["temperature"] == 0
    wire = served["wire"][0]["response_format"]
    assert wire["type"] == "json_schema" and set(wire["json_schema"]["schema"]["required"]) == fields
    assert served["structured"] == [(ns["TicketClass"], True)]
    # the break's schema leaves out exactly the right label
    labels = second["format"]["properties"]["category"]["enum"]
    assert "password" not in labels
    assert set(labels) == set(get_args(ns["TicketClass"].model_fields["category"].annotation)) - {"password"}


def test_the_lab_prints_each_route_parsed_and_the_wrong_category(served, capsys):
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    for route in ("native", "openai_wire", "langchain", "break"):
        assert f"{route}_parsed True" in out
    assert any(line.startswith("break_category ") and line != "break_category password" for line in out)


def test_the_lab_ends_with_the_local_note():
    lines = LAB.read_text(encoding="utf-8").splitlines()
    assert lines[-1].startswith("config.local_on_purpose(")
