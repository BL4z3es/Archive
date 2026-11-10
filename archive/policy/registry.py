"""The typed registry of policy keys (ADR-0011): name, type, default, description.

Validation is about type and sanity only. The owner chose no hardcoded floors,
so nothing here stops an operator from setting `forget.min_chars` to 0 or the
stopword list to empty: that is a deliberate, audited choice, not a type error.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from archive.errors import ValidationFailed

Kind = Literal["int", "bool", "str_list"]

STOPWORDS = [
    # English
    "the", "and", "for", "you", "with", "that", "this", "are", "was", "not", "but", "have",
    "from", "they", "his", "her", "she", "him", "all", "our", "your", "what", "when", "who",
    # Turkish
    "bir", "bu", "ve", "ile", "için", "gibi", "daha", "çok", "ama", "ben", "sen", "biz", "siz",
    "var", "yok", "şu", "hem", "ise", "kadar", "sonra", "çünkü", "veya", "olan", "olarak",
]  # fmt: skip


class PolicyError(ValidationFailed):
    """A policy key or value was refused (HTTP 422)."""


@dataclass(frozen=True)
class PolicyKey:
    name: str
    kind: Kind
    default: Any
    description: str
    minimum: int = 1  # ints only: type sanity, not a safety floor

    def validate(self, value: Any) -> Any:
        """The value as stored, or PolicyError naming the key and the expected type."""
        if self.kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise PolicyError(f"{self.name} must be an integer")
            if value < self.minimum:
                raise PolicyError(f"{self.name} must be an integer of at least {self.minimum}")
            return value
        if self.kind == "bool":
            if not isinstance(value, bool):
                raise PolicyError(f"{self.name} must be true or false")
            return value
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            raise PolicyError(f"{self.name} must be a list of non-empty strings")
        return list(value)


def _keys(*keys: PolicyKey) -> dict[str, PolicyKey]:
    return {k.name: k for k in keys}


REGISTRY: dict[str, PolicyKey] = _keys(
    PolicyKey("limits.episode_content_chars", "int", 65_536, "Longest episode content"),
    PolicyKey("limits.recall_text_chars", "int", 2_048, "Longest recall query text"),
    PolicyKey("limits.recall_words", "int", 64, "Most words in a recall query"),
    PolicyKey("limits.token_budget_max", "int", 200_000, "Largest token_budget accepted"),
    PolicyKey("limits.ttl_seconds_max", "int", 2_592_000, "Largest working-set ttl_seconds"),
    PolicyKey("limits.outcome_summary_chars", "int", 65_536, "Longest outcome summary"),
    PolicyKey("limits.scrub_window_chars", "int", 65_536, "Scrubber window (MAX_SCRUB_CHARS)"),
    PolicyKey("forget.min_chars", "int", 3, "Shortest folded text_match", minimum=0),
    PolicyKey("forget.whole_words", "bool", True, "text_match matches whole words only"),
    PolicyKey("forget.stopwords", "str_list", STOPWORDS, "A text_match of only these is refused"),
    PolicyKey(
        "forget.max_memories_per_text_match", "int", 200, "Most memories one text_match hits"
    ),
    PolicyKey("ids.forbidden_task_id_chars", "str_list", ["/"], "Strings a task id may not hold"),
    PolicyKey("ids.forbidden_task_ids", "str_list", [".", ".."], "Task ids that are refused"),
    PolicyKey("tenancy.reads_provision", "bool", False, "A read may create a person's database"),
)


def key_for(name: str) -> PolicyKey:
    try:
        return REGISTRY[name]
    except KeyError:
        raise PolicyError(f"unknown policy key {name!r}") from None
