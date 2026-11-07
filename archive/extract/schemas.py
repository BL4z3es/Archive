"""Decoding and sanitizing of extractor LLM output. Owner: T-010.

`ExtractionResult` and `ExtractedEntity` ignore unknown keys (an LLM may add
fields), but `Learning` forbids them (`_In`, R1). Before validation each
learning dict is stripped to `Learning`'s own fields, its predicate is folded
to snake_case English, and its confidence is clamped into [0, 1]. What still
fails pydantic triggers the caller's one retry, then `ValidationFailed`.
"""

from __future__ import annotations

import re

from pydantic import ValidationError

from archive.contracts import ExtractionResult, Learning

# Built-in predicate list when the pipeline passes none (manager decision on
# T-010); the pipeline normally passes the tenant's predicate names.
DEFAULT_PREDICATES: list[str] = [
    "lives_in",
    "works_at",
    "likes",
    "prefers",
    "works_on",
    "member_of",
    "uses_laptop",
    "related_to",
]

_LEARNING_FIELDS: frozenset[str] = frozenset(Learning.model_fields)

_NON_SNAKE = re.compile(r"[^a-z0-9]+")


def snake_case(value: str) -> str:
    """Fold any casing or separator style to snake_case ASCII English.

    Turkish I forms fold first, before lower(), so "İ" does not decompose
    into "i" + combining dot and "I" does not become "ı" via lower().
    """
    folded = value.strip()
    for dotted, plain in (("İ", "i"), ("I", "i"), ("ı", "i")):
        folded = folded.replace(dotted, plain)
    folded = folded.lower()
    folded = folded.replace("'", "").replace("’", "")
    return _TRIM_EDGES.sub("", _NON_SNAKE.sub("_", folded))


_TRIM_EDGES = re.compile(r"^_+|_+$")


def clamp_confidence(value: object) -> float:
    """Clamp to [0, 1]; anything non-numeric falls back to Learning's default."""
    try:
        return min(1.0, max(0.0, float(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.8


def sanitize_learning(raw: object) -> dict[str, object]:
    """Keep only `Learning`'s fields; snake_case the predicate; clamp confidence."""
    if not isinstance(raw, dict):
        return raw  # type: ignore[return-value]  # let pydantic reject the shape
    out: dict[str, object] = {
        key: value for key, value in raw.items() if isinstance(key, str) and key in _LEARNING_FIELDS
    }
    if isinstance(out.get("predicate"), str) and out["predicate"]:
        out["predicate"] = snake_case(out["predicate"])
    if "confidence" in out:
        out["confidence"] = clamp_confidence(out["confidence"])
    return out


def parse_result(payload: object, model_id: str) -> ExtractionResult:
    """Validate decoded JSON against `ExtractionResult` and stamp `model_id`.

    Raises `ValueError` for a non-object payload and
    `pydantic.ValidationError` for a schema violation; the caller maps both
    to retry/`ValidationFailed`.
    """
    if not isinstance(payload, dict):
        raise ValueError("extraction response is not a JSON object")
    data = dict(payload)
    learnings = data.get("learnings")
    if isinstance(learnings, list):
        data["learnings"] = [sanitize_learning(item) for item in learnings]
    result = ExtractionResult.model_validate(data)
    return result.model_copy(update={"model_id": model_id})


__all__ = [
    "DEFAULT_PREDICATES",
    "clamp_confidence",
    "parse_result",
    "sanitize_learning",
    "snake_case",
    "Learning",
    "ValidationError",
]
