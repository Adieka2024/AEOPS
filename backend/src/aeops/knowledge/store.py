"""Recalled fixes: Qdrant (local mode) + a pluggable embedder. Recalls are suggestions only."""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections.abc import Callable
from typing import Any, Protocol

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from aeops.knowledge.scrub import make_scrubber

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
    """Structured knowledge records. Kinds:

    fix            a verified fix (read: recalled as a suggestion for similar problems)
    incident       an unhealthy diagnosis with no verified fix (read: recalled, clearly labelled)
    dependency_map import graph of a repository (read: tells the patch prompt who depends on a file)
    Everything is scrubbed of secrets before it is stored.
    """

    def __init__(
        self,
        path: str | None = None,
        embedder: Embedder | None = None,
        threshold: float = 0.35,
        client: Any = None,
        scrub: Callable[[str], str] | None = None,
    ) -> None:
        self.embedder = embedder or HashEmbedder()
        self.threshold = threshold
        self.scrub = scrub or make_scrubber()
        self.client = client or (QdrantClient(path=path) if path else QdrantClient(":memory:"))
        if not self.client.collection_exists(COLLECTION):
            self.client.create_collection(
                COLLECTION,
                vectors_config=VectorParams(size=self.embedder.dim, distance=Distance.COSINE),
            )

    # -- writing -----------------------------------------------------------------------------
    def put_record(self, kind: str, key: str, text: str, payload: dict[str, Any]) -> None:
        """Insert or replace the record (kind, key). ``text`` is what gets embedded."""
        clean = self.scrub(text)
        point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{kind}:{key}"))
        self.client.upsert(
            COLLECTION,
            points=[
                PointStruct(
                    id=point_id,
                    vector=self.embedder.embed([clean])[0],
                    payload={"kind": kind, "key": key, **payload},
                )
            ],
        )

    def upsert(self, problem: str, plugin: str, fix_summary: str, diagnosis: str = "") -> None:
        problem, fix_summary = self.scrub(problem), self.scrub(fix_summary)
        self.put_record(
            "fix",
            f"{plugin}:{problem}",
            problem,
            {
                "problem": problem,
                "plugin": plugin,
                "fix": fix_summary,
                "diagnosis": self.scrub(diagnosis),
            },
        )

    def record_incident(self, plugin: str, problem: str, diagnosis: str) -> None:
        problem = self.scrub(problem)
        self.put_record(
            "incident",
            f"{plugin}:{problem}",
            problem,
            {"problem": problem, "plugin": plugin, "diagnosis": self.scrub(diagnosis)},
        )

    def put_dependency_map(self, repo_key: str, mapping: dict[str, list[str]]) -> None:
        names = ", ".join(sorted(mapping)[:40])
        self.put_record("dependency_map", repo_key, f"dependency map of {names}", {"map": mapping})

    # -- reading -----------------------------------------------------------------------------
    def get_dependency_map(self, repo_key: str) -> dict[str, list[str]] | None:
        point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"dependency_map:{repo_key}"))
        got = self.client.retrieve(COLLECTION, ids=[point_id], with_payload=True)
        return dict(got[0].payload["map"]) if got else None

    def search(
        self, text: str, top: int = 3, kinds: tuple[str, ...] = ("fix", "incident")
    ) -> list[dict[str, Any]]:
        vec = self.embedder.embed([self.scrub(text)])[0]
        hits = self.client.query_points(COLLECTION, query=vec, limit=top * 3).points
        out = []
        for h in hits:
            kind = h.payload.get("kind", "fix")  # records written before kinds existed are fixes
            if h.score < self.threshold or kind not in kinds:
                continue
            p = h.payload
            if kind == "fix":
                summary = f"[{p['plugin']}] '{p['problem']}' was fixed by: {p['fix']}"
            else:
                summary = (
                    f"[{p['plugin']}] '{p['problem']}' was seen before (diagnosis: "
                    f"{p['diagnosis']}); no verified fix is recorded"
                )
            out.append({"summary": summary, "score": round(float(h.score), 3), "kind": kind})
        return out[:top]

    # -- hooks wired into Runtime ------------------------------------------------------------
    def recall(self, text: str) -> str | None:
        hits = self.search(text)
        return " | ".join(h["summary"] for h in hits)[:600] if hits else None

    def on_verified(self, thread_id: str, plugin: str, problem: str, fix_summary: str) -> None:
        self.upsert(problem, plugin, fix_summary)

    def on_incident(self, thread_id: str, plugin: str, problem: str, diagnosis: str) -> None:
        self.record_incident(plugin, problem, diagnosis)
