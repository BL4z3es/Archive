"""A real embedder on `fastembed` (ONNX runtime, CPU), behind a lazy import.

The runtime is `fastembed` (T-008, ADR-0004), imported lazily so the package
works without it (the laptop). A spec with a revision loads exactly that
snapshot of the model's source repo (huggingface_hub `snapshot_download`
with `revision`, handed to fastembed as `specific_model_path`); fastembed on
its own would fetch whatever the repo's head is.
`embed_documents` runs in batches of 32 in a worker thread, so the event loop
never blocks on inference.
"""

from __future__ import annotations

import asyncio
import os
import re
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
        if revision != "main" and not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise EmbedderUnavailable(
                f"revision {revision!r}: use a full 40-hex commit sha (or 'main' for tests)"
            )  # refused before anything is downloaded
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
            kwargs: dict[str, Any] = {}
            if self.revision not in ("", "main"):
                kwargs["specific_model_path"] = self._pinned_snapshot(TextEmbedding)
            self._model = TextEmbedding(
                model_name=self.model_name, cache_dir=self._cache_dir, threads=self._threads,
                **kwargs,
            )  # fmt: skip
        return self._model

    def _source(self, text_embedding: Any) -> tuple[str, str]:
        """(Hugging Face repo, ONNX file in it) that fastembed would load for this model."""
        for m in text_embedding.list_supported_models():
            if m["model"] != self.model_name:
                continue
            sources = m.get("sources") or {}
            hf = sources.get("hf") if isinstance(sources, dict) else getattr(sources, "hf", None)
            if hf:
                return hf, m.get("model_file") or "model_optimized.onnx"
        raise EmbedderUnavailable(f"no Hugging Face source known for {self.model_name}")

    def _pinned_snapshot(self, text_embedding: Any) -> str:
        """Download exactly `self.revision` of the model's source repo (R10: the vectors
        under one embedder_id must come from one set of weights); refuse anything else.
        Only the ONNX file and tokenizer/config files are fetched."""
        from huggingface_hub import snapshot_download

        repo, model_file = self._source(text_embedding)
        path = snapshot_download(
            repo_id=repo,
            revision=self.revision,
            cache_dir=self._cache_dir,
            allow_patterns=[model_file, "*.json", "*.model", "*.txt"],
        )
        if os.path.basename(os.path.normpath(path)) != self.revision:
            raise EmbedderUnavailable(f"{repo}: got snapshot {path}, expected {self.revision}")
        return path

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
