"""Lab 04.08, recall typed by the student, against the shipped copy, with a fixed fake embedder. No Ollama.

The fake gives each note a fixed vector, so the scores are known for the csv query: the csv note about
0.83, the lamp return about 0.42, the email preference about 0.36; the other customer's note is as close
as the csv note.
"""

import runpy
from pathlib import Path

import pytest
from langchain_core.embeddings import Embeddings

import config
from dataflow.memory.recall import recall as shipped_recall
from tests.fixtures.lab_copy import lab_copy

LAB = Path(__file__).resolve().parents[1] / "labs" / "04_08_similarity_recall.py"


class FixedEmbedder(Embeddings):
    """Three dimensions: csv, lamp, email. The query points mostly at csv."""

    def _vec(self, text: str) -> list[float]:
        t = text.lower()
        if "upload page is slow" in t:
            return [0.8, 0.4, 0.35]
        if "csv" in t:
            return [1.0, 0.0, 0.0]
        if "lamp" in t:
            return [0.0, 1.0, 0.0]
        return [0.0, 0.0, 1.0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


@pytest.fixture
def run_lab(monkeypatch, capsys):
    def run(path: Path = LAB):
        monkeypatch.setattr(config, "EMBED_DIMS", 3)
        monkeypatch.setattr(config, "get_embeddings", lambda *a, **kw: FixedEmbedder())
        lab = runpy.run_path(str(path), run_name="__main__")
        return lab, capsys.readouterr().out.splitlines()

    return run


@pytest.mark.parametrize("which", ["module", "lab"])
def test_recall_both_copies(run_lab, which):
    lab, _ = run_lab()
    recall = shipped_recall if which == "module" else lab["recall"]
    store = lab["store"]
    query = lab["QUERY"]
    assert [h["key"] for h in recall(store, "C-2001", query, floor=0.0)] == ["csv_upload", "lamp_return", "email_pref"]
    assert [h["key"] for h in recall(store, "C-2001", query, floor=0.5)] == ["csv_upload"]
    assert all(h["namespace"] == ("customers", "C-2001") for h in recall(store, "C-2001", query))
    assert [h["key"] for h in recall(store, "C-2099", query)] == ["csv_upload"]


def test_the_floors_on_screen(run_lab):
    _, out = run_lab()
    floors = [line for line in out if line.startswith("floor ")]
    assert len(floors) == 3
    assert "'lamp_return'" in floors[1] and "'email_pref'" in floors[1]
    assert "'csv_upload'" in floors[2] and "'lamp_return'" not in floors[2]
    assert "stayed_in_namespace True" in out
    assert "other_customer_keys ['csv_upload']" in out


def test_the_break_lets_every_note_through(run_lab, tmp_path):
    copy = lab_copy(LAB, tmp_path, "        if score < floor:\n            continue\n", "")
    _, out = run_lab(copy)
    floors = [line for line in out if line.startswith("floor ")]
    assert all("'lamp_return'" in line and "'email_pref'" in line for line in floors)
