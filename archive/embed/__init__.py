"""Archive's own embedding layer (ADR-0004): implementations, registry, re-embed job.

`load(settings)` picks the embedder from `ARCHIVE_EMBEDDER`:

| Value | Embedder |
|---|---|
| `fake` or `fake:<dim>` | `FakeEmbedder` (deterministic hashing, tests and fake evals) |
| `fastembed:<model_name>[@<revision>]:<dim>` | `FastEmbedEmbedder` (real model, fastembed / ONNX runtime, T-008) |
"""

from __future__ import annotations

from archive.config import Settings
from archive.contracts import Embedder
from archive.embed.fake import FakeEmbedder


def from_spec(spec: str, cache_dir: str | None = None) -> Embedder:
    spec = spec.strip()
    if spec == "fake":
        return FakeEmbedder()
    if spec.startswith("fake:"):
        return FakeEmbedder(int(spec.split(":", 1)[1]))
    if spec.startswith("fastembed:"):
        from archive.embed.fastembed_impl import FastEmbedEmbedder

        _, rest = spec.split(":", 1)
        model, _, dim = rest.rpartition(":")
        model_name, _, revision = model.partition("@")
        if not model_name or not dim.isdigit():
            raise ValueError(f"ARCHIVE_EMBEDDER {spec!r}: expected fastembed:<model>[@<rev>]:<dim>")
        return FastEmbedEmbedder(model_name, int(dim), revision=revision or "main",
                                 cache_dir=cache_dir)  # fmt: skip
    raise ValueError(f"unknown ARCHIVE_EMBEDDER {spec!r}")


def load(settings: Settings) -> Embedder:
    return from_spec(settings.embedder)


__all__ = ["FakeEmbedder", "from_spec", "load"]
