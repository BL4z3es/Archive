"""Embedders. Archive owns its embedding model (R10).

get_embedder(name): "hashing" (default, no deps) or "model2vec" (optional
extra `embed`, implemented in archive.embed.model2vec). Names starting with
"sif"/"idf" give frequency-weighted model2vec pooling (archive.embed.weighted,
T-121); "idf" additionally needs reference_texts=<fixed reference corpus>.
"""

from archive.embed.hashing import HashingEmbedder
from archive.errors import ConfigError


def get_embedder(name: str = "hashing", **kwargs):
    if name == "hashing":
        return HashingEmbedder(**kwargs)
    if name == "model2vec":
        try:
            from archive.embed.model2vec import Model2VecEmbedder
        except ImportError as exc:  # module or optional dependency missing
            raise ConfigError(
                "model2vec embedder needs the optional extra: pip install -e '.[embed]'"
            ) from exc
        return Model2VecEmbedder(**kwargs)
    if name.startswith(("sif", "idf")):
        try:
            from archive.embed.weighted import embedder_from_name
        except ImportError as exc:  # module or optional dependency missing
            raise ConfigError(
                "weighted embedder needs the optional extra: pip install -e '.[embed]'"
            ) from exc
        return embedder_from_name(name, **kwargs)
    if name.startswith("fastembed"):
        from archive.embed.onnx import DEFAULT_MODEL, FastEmbedEmbedder

        model = name.partition(":")[2] or DEFAULT_MODEL
        return FastEmbedEmbedder(model, **kwargs)
    raise ConfigError(f"unknown embedder: {name!r}")


__all__ = ["HashingEmbedder", "get_embedder"]
