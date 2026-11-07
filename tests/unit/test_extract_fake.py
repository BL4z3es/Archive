"""FakeExtractor: deterministic, offline extraction for tests and evals.

Covers: English and Turkish patterns (with vowel-harmony suffix variants),
original-spelling entity names, unmatched sentences producing nothing,
predicate filtering, dedup, custom rules, and protocol shape.
"""

from __future__ import annotations

from archive.contracts import ExtractionResult, Extractor
from archive.extract.fake import FakeExtractor, Rule, default_rules
from archive.extract.schemas import DEFAULT_PREDICATES


def learnings(result: ExtractionResult) -> dict[str, object]:
    return {(ln.subject, ln.predicate, ln.object): ln for ln in result.learnings}


async def test_english_lives_in_and_moved_to():
    result = await FakeExtractor().extract("Ayla lives in Ankara. Ayla moved to Istanbul.", [], [])
    found = learnings(result)
    assert ("Ayla", "lives_in", "Ankara") in found
    assert ("Ayla", "lives_in", "Istanbul") in found
    assert all(ln.kind == "fact" for ln in result.learnings)
    names = {e.name for e in result.entities}
    assert {"Ayla", "Ankara", "Istanbul"} <= names


async def test_turkish_locative_and_dative():
    result = await FakeExtractor().extract(
        "Ayla Istanbul'da yaşıyor. Demir Iğdır'a taşındı.", [], []
    )
    found = learnings(result)
    assert ("Ayla", "lives_in", "Istanbul") in found
    assert ("Demir", "lives_in", "Iğdır") in found


async def test_turkish_bare_suffixes_and_vowel_harmony():
    result = await FakeExtractor().extract(
        "Ayla Ankarada yaşıyor. Demir İzmir'e taşındı. Ayşe Bursaya taşındı.", [], []
    )
    found = learnings(result)
    assert ("Ayla", "lives_in", "Ankara") in found
    assert ("Demir", "lives_in", "İzmir") in found
    assert ("Ayşe", "lives_in", "Bursa") in found


async def test_works_at_both_languages():
    result = await FakeExtractor().extract(
        "Ayla works at Axiom AGI. Demir Teknofest'te çalışıyor.", [], []
    )
    found = learnings(result)
    assert ("Ayla", "works_at", "Axiom") in found  # multi-word object: first word
    assert ("Demir", "works_at", "Teknofest") in found


async def test_likes_both_languages():
    result = await FakeExtractor().extract(
        "Ayla likes coffee. Demir kahve'yi seviyor. Ayşe İstanbul'u seviyor.", [], []
    )
    found = learnings(result)
    assert ("Ayla", "likes", "coffee") in found
    assert ("Demir", "likes", "kahve") in found
    assert ("Ayşe", "likes", "İstanbul") in found
    assert all(ln.kind == "preference" for ln in result.learnings)


async def test_prefers():
    result = await FakeExtractor().extract("Ayla prefers tea.", [], [])
    found = learnings(result)
    assert ("Ayla", "prefers", "tea") in found


async def test_procedure_pattern():
    result = await FakeExtractor().extract(
        "To deploy Archive, run migrations then restart the service.", [], []
    )
    assert len(result.learnings) == 1
    learning = result.learnings[0]
    assert learning.kind == "procedure"
    assert learning.predicate is None
    assert learning.statement.startswith("To deploy Archive")
    assert result.entities == []


async def test_unmatched_sentences_produce_nothing():
    result = await FakeExtractor().extract("The meeting was long. Bugün hava çok güzel.", [], [])
    assert result.learnings == []
    assert result.entities == []


async def test_entity_names_keep_original_spelling():
    result = await FakeExtractor().extract("Ayla İstanbul'da yaşıyor.", [], [])
    names = {e.name for e in result.entities}
    assert "İstanbul" in names  # not Istanbul
    assert result.learnings[0].object == "İstanbul"


async def test_known_entities_argument_accepted():
    result = await FakeExtractor().extract("Ayla lives in Ankara.", [], ["Ayla", "Ankara"])
    assert ("Ayla", "lives_in", "Ankara") in learnings(result)


async def test_predicates_filter():
    text = "Ayla lives in Ankara. Ayla likes coffee."
    full = await FakeExtractor().extract(text, [], [])
    assert len(full.learnings) == 2

    only_lives = await FakeExtractor().extract(text, [], [], predicates=["lives_in"])
    subjects = [ln.subject for ln in only_lives.learnings]
    assert subjects == ["Ayla"]

    none = await FakeExtractor().extract(text, [], [], predicates=[])
    assert none.learnings == []  # procedure would survive, but there is none


async def test_procedure_survives_empty_predicate_list():
    result = await FakeExtractor().extract("To reset, unplug the box.", [], [], predicates=[])
    assert len(result.learnings) == 1 and result.learnings[0].kind == "procedure"


async def test_episodes_are_included():
    result = await FakeExtractor().extract("no facts", ["Demir Iğdır'da yaşıyor"], [])
    assert ("Demir", "lives_in", "Iğdır") in learnings(result)


async def test_dedup_same_statement():
    result = await FakeExtractor().extract("Ayla lives in Ankara. Ayla lives in Ankara.", [], [])
    assert len(result.learnings) == 1


async def test_model_id_and_protocol():
    extractor = FakeExtractor()
    assert extractor.model_id == "fake-rules@1"
    assert isinstance(extractor, Extractor)
    result = await extractor.extract("s", [], [])
    assert isinstance(result, ExtractionResult)
    assert result.model_id == "fake-rules@1"


async def test_default_predicates_cover_default_rules():
    # Every predicate a default rule emits must be in the default list.
    emitted = {"lives_in", "works_at", "likes", "prefers"}
    assert emitted <= set(DEFAULT_PREDICATES)


async def test_custom_rule_list_is_used():
    def build(match):
        return [], []

    rules = [
        Rule(
            pattern=__import__("re").compile(r"(?P<subject>Bob)\s+drives\s+(?P<object>Volvo)"),
            build=build,
        )
    ]
    result = await FakeExtractor(rules=rules).extract("Bob lives in Ankara.", [], [])
    assert result.learnings == []  # default rules are not present


def test_default_rules_exist():
    assert len(default_rules()) >= 8


import pytest  # noqa: E402

from archive.extract.fake import FakeExtractor as _Fake  # noqa: E402
from archive.extract.fake import strip_case  # noqa: E402


@pytest.mark.parametrize(
    ("word", "case", "stem"),
    [
        ("çayı", "acc", "çay"),
        ("kahveyi", "acc", "kahve"),
        ("müziği", "acc", "müzik"),
        ("köyü", "acc", "köy"),
        ("dağı", "acc", "dağ"),
        ("İzmire", "dat", "İzmir"),
        ("Bursaya", "dat", "Bursa"),
        ("Bursa'ya", "dat", "Bursa"),
        ("Ankarada", "loc", "Ankara"),
        ("İzmir'de", "loc", "İzmir"),
        ("Ankara", "loc", "Ankara"),
    ],
)
def test_strip_case(word, case, stem):
    assert strip_case(word, case) == stem


@pytest.mark.parametrize(
    ("text", "obj"),
    [
        ("Ece çayı seviyor.", "çay"),
        ("Ece kahveyi seviyor.", "kahve"),
        ("Ece müziği seviyor.", "müzik"),
        ("Ayla İzmire taşındı.", "İzmir"),
        ("Ayla Bursa'ya taşındı.", "Bursa"),
        ("Kerem Ankarada çalışıyor.", "Ankara"),
    ],
)
async def test_turkish_suffix_objects(text, obj):
    result = await _Fake().extract(text, [], [])
    assert [lr.object for lr in result.learnings] == [obj]
