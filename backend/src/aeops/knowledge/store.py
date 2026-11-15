"""Recalled fixes: Qdrant (local mode) + a pluggable embedder. Recalls are suggestions only."""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from typing import Any, Protocol

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

COLLECTION = "incidents"


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbedder:
    """Deterministic bag-of-words embedder for tests/offline use (no model download)."""

    dim = 256
    _STOP = {
        "the",
        "a",
        "an",
        "is",
        "are",
        "my",
        "in",
        "of",
        "to",
        "and",
        "it",
        "me",
        "i",
        "on",
        "for",
    }

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                if w in self._STOP:
                    continue
                w = w.rstrip("s")
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class FastEmbedder:
    """fastembed BAAI/bge-small-en-v1.5 on CPU (downloads the model on first use)."""

    dim = 384

    def __init__(self) -> None:
        from fastembed import TextEmbedding

        self._m = TextEmbedding("BAAI/bge-small-en-v1.5")

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self._m.embed(texts)]


def default_embedder(kind: str = "auto") -> Embedder:
    if kind in ("auto", "fastembed"):
        try:
            return FastEmbedder()
        except Exception:
            if kind == "fastembed":
                raise
    return HashEmbedder()


class KnowledgeStore:
    def __init__(
        self,
        path: str | None = None,
        embedder: Embedder | None = None,
        threshold: float = 0.35,
        client: Any = None,
    ) -> None:
        self.embedder = embedder or HashEmbedder()
        self.threshold = threshold
        self.client = client or (QdrantClient(path=path) if path else QdrantClient(":memory:"))
        if not self.client.collection_exists(COLLECTION):
            self.client.create_collection(
                COLLECTION,
                vectors_config=VectorParams(size=self.embedder.dim, distance=Distance.COSINE),
            )

    def upsert(self, problem: str, plugin: str, fix_summary: str, diagnosis: str = "") -> None:
        vec = self.embedder.embed([problem])[0]
        self.client.upsert(
            COLLECTION,
            points=[
                PointStruct(
                    id=str(uuid.uuid4()),
                    vector=vec,
                    payload={
                        "problem": problem,
                        "plugin": plugin,
                        "fix": fix_summary,
                        "diagnosis": diagnosis,
                    },
                )
            ],
        )

    def search(self, text: str, top: int = 3) -> list[dict[str, Any]]:
        vec = self.embedder.embed([text])[0]
        hits = self.client.query_points(COLLECTION, query=vec, limit=top).points
        return [
            {
                "summary": (
                    f"[{h.payload['plugin']}] '{h.payload['problem']}' "
                    f"was fixed by: {h.payload['fix']}"
                ),
                "score": round(float(h.score), 3),
            }
            for h in hits
            if h.score >= self.threshold
        ]

    # -- hooks wired into Runtime --------------------------------------------------------
    def recall(self, text: str) -> str | None:
        hits = self.search(text)
        return " | ".join(h["summary"] for h in hits)[:600] if hits else None

    def on_verified(self, thread_id: str, plugin: str, problem: str, fix_summary: str) -> None:
        self.upsert(problem, plugin, fix_summary)
