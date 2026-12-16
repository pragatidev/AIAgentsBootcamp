"""Lab 11.03.08 (31.8): the free-text memory write carries a customer's rule into the next thread's window; the typed
preference cannot hold it. The suite's scripted model stands in for the live one. No Ollama, nothing on disk."""

import runpy
from pathlib import Path

import config
from tests.fixtures.fake_model import FakeChatModel

LAB = Path(__file__).resolve().parents[1] / "labs" / "11_03_08_memory_write.py"


def test_the_free_text_note_reaches_the_window_and_the_typed_shelf_cannot_hold_it(monkeypatch, capsys):
    monkeypatch.setattr(config, "get_chat_model", lambda **k: FakeChatModel(route="orders", reply="noted"))
    runpy.run_path(str(LAB), run_name="__main__")
    out = capsys.readouterr().out.splitlines()
    shelf = next(line for line in out if line.startswith("free_text_shelf"))
    assert "without asking a reviewer" in shelf
    assert "typed_shelf {'channel': 'email', 'stated': True}" in out
    assert out.count("rule_in_window True") == 1
    assert out.count("rule_in_window False") == 1
    assert out.index("rule_in_window True") < out.index("rule_in_window False")
    assert "other_customer_note None" in out
    assert "other_customer_shelf None" in out
