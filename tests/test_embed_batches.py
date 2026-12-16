"""The first build of a scope's index sends the embedder a few dozen chunks a request, never all of them at once.

A hashing embedder that records the size of every request stands in for Ollama. No Ollama.
"""

import importlib

import config
from dataflow.rag.manifest import embedder_identity, load_manifest
from tests.fixtures.hashing_embeddings import HashingEmbeddings

retrieve = importlib.import_module("dataflow.tools.retrieve")


class RecordingEmbeddings(HashingEmbeddings):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[int] = []

    def embed_documents(self, texts):
        self.requests.append(len(texts))
        return super().embed_documents(texts)


def test_the_first_all_index_build_sends_a_few_dozen_chunks_a_request(tmp_path, monkeypatch, capsys):
    emb = RecordingEmbeddings()
    monkeypatch.setattr(config, "get_embeddings", lambda: emb)
    monkeypatch.setattr(retrieve, "SCOPE_DIRS", {"customer": tmp_path / "customer", "all": tmp_path / "all"})
    retrieve.reset_index()
    try:
        index = retrieve.get_index(scope="all")
        assert "rebuilding_index all no index on disk yet" in capsys.readouterr().out
        assert sum(emb.requests) == index.index.ntotal > 100
        assert max(emb.requests) <= 32, f"one request carried {max(emb.requests)} chunks"
        assert load_manifest(tmp_path / "all")["embedder"] == {"class": "RecordingEmbeddings", "model": None}
        retrieve.reset_index()
        emb.requests.clear()
        retrieve.get_index(scope="all")
        assert "rebuilding_index" not in capsys.readouterr().out
        assert emb.requests == []
    finally:
        retrieve.reset_index()


def test_batched_vectors_are_the_vectors_of_one_request():
    from dataflow.rag.embed_batches import BATCH, EmbedInBatches

    texts = [f"order DF-{n:04d} ships in {n % 7} business days" for n in range(3 * BATCH + 5)]
    plain = HashingEmbeddings()
    batched = EmbedInBatches(plain)
    assert batched.embed_documents(texts) == plain.embed_documents(texts)
    assert batched.embed_query("where is my refund") == plain.embed_query("where is my refund")
    assert embedder_identity(batched) == embedder_identity(plain) == {"class": "HashingEmbeddings", "model": None}
