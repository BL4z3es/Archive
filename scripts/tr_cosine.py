"""T-120 Turkish check: cosine of 5 TR/EN paraphrase pairs vs 5 unrelated pairs.

Usage: env/bin/python -I scripts/tr_cosine.py <embedder-name> ...
Prints one row per model.
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

import numpy as np

from archive.embed import get_embedder

PARAPHRASE = [
    ("Bugün hava çok güzel.", "The weather is very nice today."),
    ("Kitabı masanın üstüne koydum.", "I put the book on the table."),
    ("Yarın sabah erken kalkmam gerekiyor.", "I need to get up early tomorrow morning."),
    ("Kedim her sabah beni uyandırıyor.", "My cat wakes me up every morning."),
    ("Bu yemeği çok seviyorum.", "I really like this dish."),
]
UNRELATED = [
    ("Bugün hava çok güzel.", "The stock market closed higher yesterday."),
    ("Kitabı masanın üstüne koydum.", "She enjoys swimming in the ocean."),
    ("Yarın sabah erken kalkmam gerekiyor.", "The computer needs a new battery."),
    ("Kedim her sabah beni uyandırıyor.", "They built a bridge across the river."),
    ("Bu yemeği çok seviyorum.", "The train arrives at five o'clock."),
]


def main(names: list[str]) -> None:
    for name in names:
        emb = get_embedder(name)
        tr = [p[0] for p in PARAPHRASE] + [p[0] for p in UNRELATED]
        en = [p[1] for p in PARAPHRASE] + [p[1] for p in UNRELATED]
        V = emb.embed(tr + en)
        n = len(PARAPHRASE)
        sims = np.diag(V[: 2 * n] @ V[2 * n :].T)
        para = float(np.mean(sims[:n]))
        unre = float(np.mean(sims[n:]))
        print(f"{name}: paraphrase={para:.3f} unrelated={unre:.3f} gap={para - unre:.3f}")


if __name__ == "__main__":
    main(sys.argv[1:] or ["model2vec"])
