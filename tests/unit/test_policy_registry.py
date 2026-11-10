"""Policy registry, validation and the places that must work without a database (ADR-0011)."""

from __future__ import annotations

import pytest

from archive import policy
from archive.commit import scrubber
from archive.commit.service import JobNotFound as ServiceJobNotFound
from archive.errors import ERRORS_BY_CODE, JobNotFound, ValidationFailed
from archive.forget import core
from archive.policy.registry import REGISTRY, STOPWORDS, PolicyError, key_for

EXPECTED_DEFAULTS = {
    "limits.episode_content_chars": 65536,
    "limits.recall_text_chars": 2048,
    "limits.recall_words": 64,
    "limits.token_budget_max": 200000,
    "limits.ttl_seconds_max": 2592000,
    "limits.outcome_summary_chars": 65536,
    "limits.scrub_window_chars": 65536,
    "forget.min_chars": 3,
    "forget.whole_words": True,
    "forget.max_memories_per_text_match": 200,
    "ids.forbidden_task_id_chars": ["/"],
    "ids.forbidden_task_ids": [".", ".."],
    "tenancy.reads_provision": False,
}


def test_registry_defaults_are_the_approved_ones():
    for name, default in EXPECTED_DEFAULTS.items():
        assert REGISTRY[name].default == default, name
    assert set(REGISTRY) == set(EXPECTED_DEFAULTS) | {"forget.stopwords"}
    assert 35 <= len(STOPWORDS) <= 60
    assert {"the", "and", "for", "you", "with", "bir", "bu", "ve", "ile", "için", "gibi"} <= set(
        STOPWORDS
    )
    assert {"daha", "çok", "ama"} <= set(STOPWORDS)
    assert "can" not in STOPWORDS  # also a Turkish given name


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("limits.recall_words", "64"),
        ("limits.recall_words", 6.5),
        ("limits.recall_words", True),
        ("limits.recall_words", 0),
        ("limits.recall_words", None),
        ("forget.min_chars", -1),
        ("forget.whole_words", 1),
        ("forget.whole_words", "true"),
        ("forget.stopwords", "the"),
        ("forget.stopwords", ["the", 3]),
        ("forget.stopwords", ["the", ""]),
        ("ids.forbidden_task_ids", {"a": 1}),
    ],
)
def test_wrong_types_are_refused(key, bad):
    with pytest.raises(PolicyError) as exc:
        key_for(key).validate(bad)
    assert key in exc.value.message and exc.value.http_status == 422


def test_unknown_key_is_refused_and_good_values_pass():
    with pytest.raises(PolicyError, match="unknown policy key"):
        key_for("limits.nope")
    assert key_for("forget.min_chars").validate(0) == 0  # no hardcoded floor (ADR-0011)
    assert key_for("forget.stopwords").validate([]) == []
    assert key_for("forget.whole_words").validate(False) is False


def test_job_not_found_lives_in_errors_and_the_old_import_still_works():
    assert ServiceJobNotFound is JobNotFound
    assert JobNotFound.code == "job_not_found" and JobNotFound.http_status == 404
    assert ERRORS_BY_CODE["job_not_found"] is JobNotFound


def test_scrubber_falls_back_to_its_constant_without_a_store(monkeypatch):
    policy.clear_cache()
    monkeypatch.setattr(scrubber, "MAX_SCRUB_CHARS", 100)
    calls: list[int] = []
    real = scrubber._spans
    monkeypatch.setattr(scrubber, "_spans", lambda t: (calls.append(len(t)), real(t))[1])
    scrubber.scrub("x" * 300)
    assert len(calls) > 1 and max(calls) <= 100


def rules(**kw):
    base = {"min_chars": 3, "whole_words": True, "stopwords": frozenset({"the", "için", "bir"}),
            "max_memories": 2}  # fmt: skip
    return core.Rules(**{**base, **kw})


def test_forget_needle_rules():
    core.check_needle(None, rules())
    core.check_needle("Ankara", rules())
    with pytest.raises(ValidationFailed, match="at least 3"):
        core.check_needle("ab", rules())
    core.check_needle("ab", rules(min_chars=2))
    with pytest.raises(ValidationFailed, match="common words"):
        core.check_needle("The", rules())
    with pytest.raises(ValidationFailed, match="common words"):
        core.check_needle("İÇİN bir", rules(stopwords=frozenset({"için", "bir"})))  # folded
    core.check_needle("the ankara", rules())  # one real word is enough
    core.check_needle("The", rules(stopwords=frozenset()))
    with pytest.raises(ValidationFailed, match="matches 3 memories; the limit is 2"):
        core.check_memory_cap(3, rules())
    core.check_memory_cap(2, rules())


def test_word_pattern_whole_or_substring():
    assert core.word_pattern("ank").search("ankara") is None
    assert core.word_pattern("ank", whole_words=False).search("ankara")


@pytest.mark.parametrize("task_id", ["a\x00b", "a\nb", "\x7f"])
async def test_task_ids_with_control_characters_are_refused(task_id):
    """Checked before any policy read: NUL cannot reach a Postgres text column."""
    from archive.errors import ValidationFailed
    from archive.policy.enforce import check_task_id

    with pytest.raises(ValidationFailed):
        await check_task_id(task_id)
