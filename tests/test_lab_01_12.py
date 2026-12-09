"""Lab 01.12, the same call on a hosted key. No key, no network: a recorded reply stands in for Anthropic.

The recorded reply (tests/fixtures/hosted_usage_01_12.json) came from one real run on claude-haiku-5-5; its message id
is replaced and it holds no key.
"""

import json
import runpy
from pathlib import Path

import anthropic
import openai
import pytest
from anthropic.types import Message
from langchain_core.messages import AIMessage
from openai.types.chat import ChatCompletion

import config

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "labs" / "01_12_same_call_hosted_key.py"
SAVED = json.loads((ROOT / "tests" / "fixtures" / "hosted_usage_01_12.json").read_text(encoding="utf-8"))


@pytest.fixture
def no_hosted(monkeypatch):
    for name in ("OPENAI", "ANTHROPIC", "GOOGLE"):
        monkeypatch.delenv(f"{name}_API_KEY", raising=False)
        monkeypatch.setattr(config, f"{name}_CHAT_MODEL", "")
    monkeypatch.setattr(config, "_warned_no_model_id", set())
    return monkeypatch


def test_the_recorded_usage_gives_the_three_numbers():
    usage = Message.model_validate(SAVED["message"]).usage
    assert usage.input_tokens > 0 and usage.output_tokens > 0
    lc = SAVED["langchain_usage"]
    assert lc["total_tokens"] == lc["input_tokens"] + lc["output_tokens"]
    ollama = SAVED["ollama"]["usage"]
    assert ollama["total_tokens"] == ollama["prompt_tokens"] + ollama["completion_tokens"]
    assert SAVED["message"]["id"] == "msg_removed"


def test_no_key_skips_in_one_line_and_ends_cleanly(no_hosted, capsys):
    ns = runpy.run_path(str(LAB), run_name="__main__")
    assert ns["READY"] is False
    out = capsys.readouterr().out.splitlines()
    assert out[1].startswith("hosted skipped: ANTHROPIC_API_KEY is not set")
    assert len(out) == 2


def test_a_key_without_a_model_id_skips_and_says_which(no_hosted, capsys):
    no_hosted.setenv("ANTHROPIC_API_KEY", "fake-key-for-the-hosted-lab-test")
    ns = runpy.run_path(str(LAB), run_name="__main__")
    assert ns["READY"] is False
    out = capsys.readouterr().out.splitlines()
    assert out[1].startswith("hosted skipped: ANTHROPIC_API_KEY is set but ANTHROPIC_CHAT_MODEL is empty")


def test_the_hosted_path_prints_the_three_columns(no_hosted, capsys):
    no_hosted.setenv("ANTHROPIC_API_KEY", "fake-key-for-the-hosted-lab-test")
    no_hosted.setattr(config, "ANTHROPIC_CHAT_MODEL", SAVED["message"]["model"])
    sent = []

    class FakeMessages:
        def create(self, **kw):
            sent.append(kw)
            return Message.model_validate(SAVED["message"])

    class FakeAnthropic:
        def __init__(self, **kw):
            self.messages = FakeMessages()

    class FakeCompletions:
        def create(self, **kw):
            return ChatCompletion.model_validate(SAVED["ollama"])

    class FakeOpenAI:
        def __init__(self, **kw):
            self.chat = type("Chat", (), {"completions": FakeCompletions()})()

    class FakeChat:
        def invoke(self, text):
            return AIMessage(content="saved", usage_metadata=SAVED["langchain_usage"])

    no_hosted.setattr(anthropic, "Anthropic", FakeAnthropic)
    no_hosted.setattr(openai, "OpenAI", FakeOpenAI)
    no_hosted.setattr(config, "get_chat_model", lambda **kw: FakeChat())
    runpy.run_path(str(LAB), run_name="__main__")
    assert sent[0]["thinking"] == {"type": "disabled"} and "temperature" not in sent[0]
    out = capsys.readouterr().out.splitlines()
    usage = SAVED["message"]["usage"]
    prompt_row = next(line for line in out if line.startswith("prompt in"))
    assert f"input_tokens={usage['input_tokens']}" in prompt_row
    assert f"prompt_tokens={SAVED['ollama']['usage']['prompt_tokens']}" in prompt_row
    reply_row = next(line for line in out if line.startswith("reply out"))
    assert f"output_tokens={usage['output_tokens']}" in reply_row
    assert "lc_provider ANTHROPIC" in out
