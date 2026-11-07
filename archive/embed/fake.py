"""FakeEmbedder: deterministic, normalized, no model (ADR-0004).

Vectors are feature hashes of folded word tokens and character trigrams, so
texts that share words (or most of a word) get similar vectors. That makes
vector recall meaningful enough for unit tests and the fake eval target,
while staying byte-for-byte reproducible on every machine.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata

WORD = re.compile(r"\w+", re.UNICODE)


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("İ", "i").replace("I", "i").replace("ı", "i")
    return text.casefold().replace("̇", "")


def _features(text: str) -> list[str]:
    words = WORD.findall(_fold(text))
    feats = [f"w:{w}" for w in words]
    for w in words:
        padded = f"#{w}#"
        feats.extend(f"c:{padded[i : i + 3]}" for i in range(max(len(padded) - 2, 1)))
    return feats


class FakeEmbedder:
    def __init__(self, dim: int = 64) -> None:
        self.dim = dim
        self.embedder_id = f"fake-hash@1:{dim}"

    def vector(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for feat in _features(text):
            h = hashlib.blake2b(feat.encode(), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "big") % self.dim
            sign = 1.0 if h[4] & 1 else -1.0
            v[idx] += sign * (2.0 if feat.startswith("w:") else 1.0)
        norm = math.sqrt(sum(x * x for x in v))
        if norm == 0:
            v[0] = 1.0
            return v
        return [x / norm for x in v]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.vector(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self.vector(text)
