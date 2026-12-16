"""Send an embedder a few dozen texts a request, never a whole knowledge base at once.

The first build of the "all" index embeds about 500 chunks. Sent as one
request, Ollama on a Windows laptop can refuse some of the connections it
makes to its own embedding runner, and the build fails with a 400:
Post ".../tokenize": ... actively refused it. The same texts sent BATCH at a
time get the same vectors, and the build goes through. get_index's first
build of a scope uses this wrapper (dataflow/tools/retrieve.py).
"""

from __future__ import annotations

from typing import Any

from langchain_core.embeddings import Embeddings

BATCH = 32


class EmbedInBatches(Embeddings):
    """Wraps an embedder: embed_documents sends at most `batch` texts a request; a query goes straight through.

    index_meta.json names the wrapped embedder (manifest.embedder_identity reads `wrapped`), so an index built
    through the wrapper is the same index to every later check.
    """

    def __init__(self, wrapped: Any, batch: int = BATCH) -> None:
        self.wrapped = wrapped
        self.batch = batch

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch):
            vectors.extend(self.wrapped.embed_documents(texts[start : start + self.batch]))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.wrapped.embed_query(text)
