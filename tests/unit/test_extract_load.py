"""`extract.load` selection, the shared prompt, and learning sanitization."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from archive.config import Settings
from archive.extract import ExtractionFailed, load
from archive.extract.fake import FakeExtractor
from archive.extract.openai_compat import OpenAICompatExtractor
from archive.extract.prompt import EXTRACTION_PROMPT, render_prompt
from archive.extract.schemas import (
    DEFAULT_PREDICATES,
    clamp_confidence,
    parse_result,
    sanitize_learning,
    snake_case,
)


def settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_empty_base_url_selects_fake():
    extractor = load(settings(extractor_base_url=""))
    assert isinstance(extractor, FakeExtractor)
    assert extractor.model_id == "fake-rules@1"


def test_base_url_selects_openai_compat():
    extractor = load(
        settings(
            extractor_base_url="https://llm.example/v1",
            extractor_model="gpt-test",
            extractor_api_key=None,
        )
    )
    assert isinstance(extractor, OpenAICompatExtractor)
    assert extractor.model_id == "gpt-test"
    assert extractor.api_key is None  # no key: no Authorization header


def test_api_key_is_taken_from_secretstr():
    from pydantic import SecretStr

    extractor = load(
        settings(
            extractor_base_url="https://llm.example/v1",
            extractor_model="m",
            extractor_api_key=SecretStr("abc"),
        )
    )
    assert isinstance(extractor, OpenAICompatExtractor)
    assert extractor.api_key == "abc"
    assert extractor.timeout == settings().extractor_timeout


def test_timeout_propagates():
    extractor = load(
        settings(extractor_base_url="https://x/v1", extractor_model="m", extractor_timeout=7.5)
    )
    assert isinstance(extractor, OpenAICompatExtractor)
    assert extractor.timeout == 7.5


def test_prompt_mentions_predicates_entities_and_turkish_rule():
    text = render_prompt(["lives_in", "works_at"], ["Ayla", "İstanbul"])
    assert "- lives_in" in text and "- works_at" in text
    assert "- Ayla" in text and "- İstanbul" in text
    assert "Turkish" in text and "spelling" in text
    assert "{known_entities}" not in text and "{predicates}" not in text


def test_prompt_empty_lists():
    text = render_prompt([], [])
    assert "- (none)" in text


def test_prompt_is_a_constant_template():
    assert "{predicates}" in EXTRACTION_PROMPT
    assert "{known_entities}" in EXTRACTION_PROMPT


def test_snake_case_folds_common_styles():
    assert snake_case("Lives In") == "lives_in"
    assert snake_case("works-at") == "works_at"
    assert snake_case("WORKS_AT") == "works_at"
    assert snake_case("  works_at  ") == "works_at"
    assert snake_case("Tercih Ediyor") == "tercih_ediyor"
    assert snake_case("TERCİH") == "tercih"


def test_clamp_confidence():
    assert clamp_confidence(2.5) == 1.0
    assert clamp_confidence(-1) == 0.0
    assert clamp_confidence(0.42) == 0.42
    assert clamp_confidence("bad") == 0.8
    assert clamp_confidence(None) == 0.8


def test_sanitize_learning_drops_unknown_keys():
    sanitized = sanitize_learning(
        {
            "statement": "s",
            "evidence": "ep3",
            "subject": "A",
            "predicate": "Lives In",
            "confidence": 3,
        }
    )
    assert sanitized == {
        "statement": "s",
        "subject": "A",
        "predicate": "lives_in",
        "confidence": 1.0,
    }


def test_sanitize_learning_passes_non_dict_through():
    assert sanitize_learning("not a dict") == "not a dict"


def test_parse_result_stamps_model_id_and_ignores_extra_keys():
    payload = {
        "entities": [{"name": "Ayla", "language": "tr"}],  # extra key ignored
        "learnings": [{"statement": "s", "predicate": "Lives In", "confidence": 9}],
        "usage": {"tokens": 3},
    }
    result = parse_result(payload, "m@1")
    assert result.model_id == "m@1"
    assert result.entities[0].name == "Ayla"
    assert result.learnings[0].predicate == "lives_in"
    assert result.learnings[0].confidence == 1.0


def test_parse_result_rejects_bad_learning():
    with pytest.raises(ValidationError):
        parse_result({"learnings": [{"statement": "s", "kind": "nonsense"}]}, "m")


def test_parse_result_rejects_non_object():
    with pytest.raises(ValueError):
        parse_result([1, 2], "m")


def test_default_predicates_are_the_manager_list():
    assert DEFAULT_PREDICATES == [
        "lives_in",
        "works_at",
        "likes",
        "prefers",
        "works_on",
        "member_of",
        "uses_laptop",
        "related_to",
    ]


def test_extraction_failed_is_an_archive_error():
    from archive.errors import ArchiveError

    assert issubclass(ExtractionFailed, ArchiveError)
    error = ExtractionFailed("extraction request failed")
    assert "extraction" in str(error)


def test_extraction_failed_not_in_frozen_error_table():
    # ExtractionFailed is worker-internal, not an API error code (R1 table).
    from archive.errors import ERRORS_BY_CODE

    assert "extraction_failed" not in ERRORS_BY_CODE
