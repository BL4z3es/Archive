"""Disk cache for embeddings in eval runs (T-118), so long runs survive restarts.

`python -m evals.run --embedder "cache:<name>"` wraps `get_embedder(<name>)`. Vectors are
stored in SQLite under `ARCHIVE_EMBED_CACHE` (default `.embed-cache.sqlite3`), keyed by
the embedder id and the text, so a restarted run re-embeds only what it had not reached.
Research tooling only: Archive itself never uses it.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from collections.abc import Sequence

import numpy as np

from archive.embed import get_embedder


class CachedEmbedder:
    def __init__(self, name: str, path: str | None = None) -> None:
        self._inner = get_embedder(name)
        self.embedder_id = self._inner.embedder_id
        self.dim = self._inner.dim
        self._path = path or os.environ.get("ARCHIVE_EMBED_CACHE", ".embed-cache.sqlite3")
        self._db = sqlite3.connect(self._path, timeout=120, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("CREATE TABLE IF NOT EXISTS vec (key TEXT PRIMARY KEY, v BLOB NOT NULL)")
        self._db.commit()

    def _key(self, text: str) -> str:
        return hashlib.sha256(f"{self.embedder_id}\0{text}".encode()).hexdigest()

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        return self._cached(texts, "", self._inner.embed)

    def __getattr__(self, name: str):
        # query mode only when the wrapped embedder has one (archive.embed.embed_queries)
        if name == "embed_query" and hasattr(self._inner, "embed_query"):
            return lambda texts: self._cached(texts, "query\0", self._inner.embed_query)
        raise AttributeError(name)

    def _cached(self, texts: Sequence[str], mode: str, fn) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        keys = [self._key(mode + t) for t in texts]
        found: dict[str, np.ndarray] = {}
        for i in range(0, len(keys), 500):
            chunk = keys[i : i + 500]
            marks = ",".join("?" * len(chunk))
            for k, v in self._db.execute(f"SELECT key, v FROM vec WHERE key IN ({marks})", chunk):
                found[k] = np.frombuffer(v, dtype=np.float32)
        missing = [i for i, k in enumerate(keys) if k not in found]
        if missing:
            new = fn([texts[i] for i in missing])
            rows = [(keys[i], new[j].astype(np.float32).tobytes()) for j, i in enumerate(missing)]
            self._db.executemany("INSERT OR REPLACE INTO vec VALUES (?, ?)", rows)
            self._db.commit()
            for j, i in enumerate(missing):
                found[keys[i]] = new[j]
        return np.stack([found[k] for k in keys]).astype(np.float32)
