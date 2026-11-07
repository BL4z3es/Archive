"""A real embedder on `fastembed` (ONNX runtime, CPU), behind a lazy import.

The runtime is not a dependency until T-008 picks the model (ADR-0004); until
then this module imports fine and fails only when a model is loaded.
`embed_documents` runs in batches of 32 in a worker thread, so the event loop
never blocks on inference.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

BATCH = 32

# Models whose cards ask for instruction prefixes (UNVERIFIED for others: none).
PREFIXES: dict[str, tuple[str, str]] = {
    "intfloat/multilingual-e5-small": ("query: ", "passage: "),
    "intfloat/multilingual-e5-base": ("query: ", "passage: "),
}
# Models fastembed does not list but can run from the model repo's own ONNX
# export (T-008): name -> (dim, onnx file in the repo).
CUSTOM: dict[str, tuple[int, str]] = {
    "intfloat/multilingual-e5-small": (384, "onnx/model.onnx"),
}


def _register_custom(text_embedding: Any, model_name: str) -> None:
    if model_name not in CUSTOM:
        return
    supported = {m["model"] for m in text_embedding.list_supported_models()}
    if model_name in supported:
        return
    from fastembed.common.model_description import ModelSource, PoolingType

    dim, model_file = CUSTOM[model_name]
    text_embedding.add_custom_model(
        model=model_name, pooling=PoolingType.MEAN, normalization=True,
        sources=ModelSource(hf=model_name), dim=dim, model_file=model_file,
    )  # fmt: skip


def default_cache_dir() -> str | None:
    """Where models live: FASTEMBED_CACHE_PATH, else $HF_HOME/fastembed.

    fastembed's own default is a temp directory, which the systemd units make
    private (PrivateTmp): the model would be downloaded again on every restart.
    """
    if os.environ.get("FASTEMBED_CACHE_PATH"):
        return os.environ["FASTEMBED_CACHE_PATH"]
    if os.environ.get("HF_HOME"):
        return os.path.join(os.environ["HF_HOME"], "fastembed")
    return None


class EmbedderUnavailable(RuntimeError):
    pass


class FastEmbedEmbedder:
    def __init__(
        self,
        model_name: str,
        dim: int,
        revision: str = "main",
        cache_dir: str | None = None,
        threads: int | None = None,
    ) -> None:
        self.model_name = model_name
        self.dim = dim
        self.revision = revision
        self.embedder_id = f"{model_name}@{revision}:{dim}"
        self._query_prefix, self._doc_prefix = PREFIXES.get(model_name, ("", ""))
        self._cache_dir = cache_dir or default_cache_dir()
        self._threads = threads
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            try:
                from fastembed import TextEmbedding
            except ImportError as exc:  # pragma: no cover - depends on T-008
                raise EmbedderUnavailable(
                    "fastembed is not installed; it is added by T-008 (ADR-0004)"
                ) from exc
            _register_custom(TextEmbedding, self.model_name)
            self._model = TextEmbedding(
                model_name=self.model_name, cache_dir=self._cache_dir, threads=self._threads
            )
        return self._model

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        out = [list(map(float, v)) for v in model.embed(texts, batch_size=BATCH)]
        if out and len(out[0]) != self.dim:
            raise EmbedderUnavailable(f"model returned dim {len(out[0])}, expected {self.dim}")
        return out

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for i in range(0, len(texts), BATCH):
            chunk = [self._doc_prefix + t for t in texts[i : i + BATCH]]
            vectors.extend(await asyncio.to_thread(self._embed_sync, chunk))
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        return (await asyncio.to_thread(self._embed_sync, [self._query_prefix + text]))[0]
