"""Embedding providers.

- TEIEmbedder: HuggingFace text-embeddings-inference serving BAAI/bge-m3 inside our own network
  (multilingual, strong on Bahasa Indonesia; toolkit text never leaves the network for indexing).
- HashEmbedder: deterministic, offline bag-of-words hashing. Used in tests and as a no-download fallback.
  It only captures word overlap (no semantics), so use TEI for real retrieval quality.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

import httpx

from app.config import get_settings


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


_TOKEN = re.compile(r"[a-z0-9]+")


class HashEmbedder:
    def __init__(self, dim: int = 1024):
        self.dim = dim

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        tokens = _TOKEN.findall(text.lower())
        feats = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
        for f in feats:
            h = int.from_bytes(hashlib.md5(f.encode()).digest()[:8], "big")
            idx = h % self.dim
            v[idx] += 1.0 if (h >> 63) == 0 else -1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


class TEIEmbedder:
    def __init__(self, url: str, dim: int = 1024, batch_size: int = 16, timeout: float = 120.0):
        self.url = url.rstrip("/")
        self.dim = dim
        self.batch_size = batch_size
        self._client = httpx.Client(timeout=timeout)

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = [t[:8000] for t in texts[i : i + self.batch_size]]
            r = self._client.post(f"{self.url}/embed", json={"inputs": batch, "normalize": True, "truncate": True})
            r.raise_for_status()
            vectors = r.json()
            for vec in vectors:
                if len(vec) != self.dim:
                    raise ValueError(f"Embedding size {len(vec)} does not match configured {self.dim}")
            out.extend(vectors)
        return out


_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        s = get_settings()
        if s.embeddings_provider == "hash":
            _embedder = HashEmbedder(s.embeddings_dim)
        elif s.embeddings_provider == "tei":
            _embedder = TEIEmbedder(s.embeddings_url, s.embeddings_dim, s.embeddings_batch_size)
        else:
            raise ValueError(f"Unknown EMBEDDINGS_PROVIDER '{s.embeddings_provider}'")
    return _embedder


def set_embedder(e: Embedder | None) -> None:
    """Tests inject a fake here."""
    global _embedder
    _embedder = e
