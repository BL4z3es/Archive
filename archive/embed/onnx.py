"""Transformer sentence embedders on CPU via fastembed (ONNX), T-117 research.

get_embedder("fastembed:<model id>"), e.g.
"fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2".
Multilingual models only for Archive memory (Turkish + English, R10).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from archive.errors import ConfigError

DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class FastEmbedEmbedder:
    def __init__(
        self, model: str = DEFAULT_MODEL, batch_size: int = 64, threads: int | None = None
    ):
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise ConfigError("fastembed is not installed: pip install fastembed") from exc
        self.model_name = model
        self.batch_size = batch_size
        self._model = TextEmbedding(model, threads=threads)
        self.dim = len(next(iter(self._model.embed(["dim probe"]))))
        self.embedder_id = f"fastembed@{model}:{self.dim}"

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        v = np.asarray(list(self._model.embed(list(texts), batch_size=self.batch_size)),
                       dtype=np.float32)  # fmt: skip
        norms = np.linalg.norm(v, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return v / norms
