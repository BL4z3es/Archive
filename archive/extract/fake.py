"""Deterministic rule-based extractor for tests and eval timelines.

`FakeExtractor` runs with no LLM and no network. It applies an ordered list
of rules; each rule pairs a regex with a builder that turns one match into
candidate entities and learnings. `extract.load` selects it when no
`extractor_base_url` is configured, and evals use it for reproducible
extraction.

Rule format (`Rule`, a list of objects of this design):
- `pattern`: compiled regex with named groups. Fact rules have `subject` and
  `object`; the procedure rule has `goal` and `steps`.
- `build`: callable `(match) -> (entities, learnings)`. `fact_builder` and
  `procedure_builder` build the standard shapes; custom rules may pass any
  callable of the same signature.

Default rules (confidence 0.9 each; entity names keep the original spelling,
so İstanbul stays İstanbul and Iğdır stays Iğdır):

| Predicate | English pattern | Turkish pattern |
|---|---|---|
| lives_in | "X lives in Y", "X moved to Y" | "X Y'de yaşıyor" (-da/-de/-ta/-te) |
| lives_in | | "X Y'ye taşındı" (-a/-e/-ya/-ye) |
| works_at | "X works at Y" | "X Y'de çalışıyor" |
| likes | "X likes Y" | "X Y'yi seviyor" (-yı/-yi/-yu/-yü) |
| prefers | "X prefers Y" | (none) |
| procedure (predicate null) | "To <goal>, <steps>" at line start | English only |

Turkish suffixes match both the apostrophe forms (İstanbul'da) and the bare
forms (Ankarada); the dative and accusative also accept the y-forms
(Ankara'ya, Ankarayı). Subject and object must be capitalized words (proper
nouns), except the object of likes/prefers, which may be any single word that
is not a stopword. Sentences no rule matches produce no learnings.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from archive.contracts import (
    EntityKind,
    ExtractedEntity,
    ExtractionResult,
    Extractor,
    Learning,
    LearningKind,
)

from .dates import TURKISH_WHEN, resolve_valid_from

Build = Callable[[re.Match[str]], tuple[list[ExtractedEntity], list[Learning]]]
CONFIDENCE = 0.9
DEFAULT_TIMEZONE = "Europe/Istanbul"  # Settings.timezone default; the pipeline passes the real one

# A capitalized word, possibly multi-word: "Ayla", "Axiom AGI", "Istanbul".
_CAP = "[A-ZÇĞİÖŞÜ]"
_LOW = "[a-zçğıöşü]"
_NAME = rf"{_CAP}{_LOW}+(?:\s+{_CAP}{_LOW}+)*"
# Any single word, any case; likes/prefers objects may be common nouns.
_WORD = "[A-Za-zÇĞİÖŞÜçğıöşü]+"
_STOP = r"(?:to|the|a|an|and|of|in|at|on|for|with|bir|ve|ile|için)"
# Turkish case suffixes are not split by the regex (a bare suffix makes the
# regex backtrack into the stem: "çayı" would give "ça"). The rule captures the
# whole word, optionally with an apostrophe suffix, and `strip_case` removes it.
_SUFFIX = r"(?:['’][a-zçğıöşü]+)?"
VOWELS = frozenset("aeıioöuü")
# A Turkish time adverb may sit between subject and object: "Ayla dün Bursa'ya taşındı".
_WHEN = rf"(?:\s+{TURKISH_WHEN})?"
_SENTENCE_END = ".!?\n"


def strip_case(word: str, case: str | None) -> str:
    """Remove a Turkish locative (`loc`), dative (`dat`) or accusative (`acc`) suffix.

    Apostrophe forms split at the apostrophe (İzmir'de, Bursa'ya). Bare forms:
    the buffer-y form (kahve+yi, Bursa+ya) is taken only when the stem left
    ends in a vowel and has at least 3 letters; otherwise the consonant form
    (çay+ı, köy+ü, İzmir+e), with a final ğ read back as k on stems of 2+
    syllables (müziği -> müzik; dağı stays dağ). Known M1 limits, no word list:
    suyu -> suy, sarayı -> sara, kitabı -> kitab (b/p softening).
    """
    if case is None:
        return word
    for apostrophe in "'’":
        if apostrophe in word:
            return word.split(apostrophe, 1)[0]
    w = word
    if case == "loc":
        if len(w) > 3 and w[-2] in "dt" and w[-1] in "ae":
            return w[:-2]
        return w
    endings = "ae" if case == "dat" else "ıiuü"
    if len(w) < 3 or w[-1] not in endings:
        return w
    if w[-2] == "y" and w[-3] in VOWELS and len(w) - 2 >= 3:
        return w[:-2]
    if w[-2] not in VOWELS:
        stem = w[:-1]
        softened = case == "acc" and stem.endswith("ğ") and sum(c in VOWELS for c in stem) >= 2
        return stem[:-1] + "k" if softened else stem  # müziği -> müzik, but dağı -> dağ
    return w


def _statement(match: re.Match[str]) -> str:
    """The matched text as the statement, without trailing punctuation."""
    text = match.group(0).strip()
    return text[:-1] if text and text[-1] in ".!?" else text


def fact_builder(
    predicate: str,
    kind: LearningKind,
    subject_kind: EntityKind,
    object_kind: EntityKind,
    case: str | None = None,
) -> Build:
    """Builder for two-entity facts: subject, object, statement, confidence."""

    def build(match: re.Match[str]) -> tuple[list[ExtractedEntity], list[Learning]]:
        subject = match.group("subject").strip()
        obj = strip_case(match.group("object").strip(), case)
        learning = Learning(
            statement=_statement(match),
            kind=kind,
            subject=subject,
            predicate=predicate,
            object=obj,
            confidence=CONFIDENCE,
        )
        entities = [
            ExtractedEntity(name=subject, kind=subject_kind),
            ExtractedEntity(name=obj, kind=object_kind),
        ]
        return entities, [learning]

    return build


def procedure_builder() -> Build:
    """Builder for "To <goal>, <steps>": one learning, no entities, no predicate."""

    def build(match: re.Match[str]) -> tuple[list[ExtractedEntity], list[Learning]]:
        learning = Learning(
            statement=_statement(match),
            kind="procedure",
            subject=None,
            predicate=None,
            object=None,
            confidence=CONFIDENCE,
        )
        return [], [learning]

    return build


@dataclass(frozen=True, slots=True)
class Rule:
    """One extraction rule: a regex and the builder for its matches."""

    pattern: re.Pattern[str]
    build: Build


def _fact_rule(
    pattern: str,
    predicate: str,
    kind: LearningKind,
    subject_kind: EntityKind,
    object_kind: EntityKind,
    case: str | None = None,
) -> Rule:
    return Rule(
        pattern=re.compile(pattern),
        build=fact_builder(predicate, kind, subject_kind, object_kind, case),
    )


def default_rules() -> list[Rule]:
    """The built-in English and Turkish rules, in application order."""
    person, place, org, thing = "person", "place", "org", "thing"
    fact, pref = "fact", "preference"
    return [
        _fact_rule(
            rf"(?P<subject>{_NAME})\s+(?:lives?\s+in|moved\s+to)\s+(?P<object>{_NAME})\b",
            "lives_in",
            fact,
            person,
            place,
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME}){_WHEN}\s+(?P<object>{_NAME}{_SUFFIX})\s+yaşıyor\b",
            "lives_in",
            fact,
            person,
            place,
            "loc",
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME}){_WHEN}\s+(?P<object>{_NAME}{_SUFFIX})\s+taşındı\b",
            "lives_in",
            fact,
            person,
            place,
            "dat",
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME})\s+works?\s+at\s+(?P<object>{_NAME})\b",
            "works_at",
            fact,
            person,
            org,
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME}){_WHEN}\s+(?P<object>{_NAME}{_SUFFIX})\s+çalışıyor\b",
            "works_at",
            fact,
            person,
            org,
            "loc",
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME})\s+likes?\s+(?P<object>(?!{_STOP}\b){_WORD})",
            "likes",
            pref,
            person,
            thing,
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME}){_WHEN}\s+(?P<object>{_WORD}{_SUFFIX})\s+seviyor\b",
            "likes",
            pref,
            person,
            thing,
            "acc",
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME})\s+prefers?\s+(?P<object>(?!{_STOP}\b){_WORD})",
            "prefers",
            pref,
            person,
            thing,
        ),
        Rule(
            pattern=re.compile(r"^To\s+(?P<goal>[^,\n]+),\s*(?P<steps>.+?)\s*$", re.MULTILINE),
            build=procedure_builder(),
        ),
    ]


def _sentence(text: str, match: re.Match[str]) -> str:
    """The sentence or line around `match`, so "... Ankara yesterday" is seen."""
    start = max((text.rfind(c, 0, match.start()) for c in _SENTENCE_END), default=-1) + 1
    ends = [i for c in _SENTENCE_END if (i := text.find(c, match.end())) != -1]
    return text[start : min(ends) if ends else len(text)]


def _dated(
    learning: Learning,
    text: str,
    match: re.Match[str],
    occurred_at: datetime | None,
    timezone: str,
) -> Learning:
    if occurred_at is None or learning.valid_from is not None:
        return learning
    day = resolve_valid_from(learning.statement, occurred_at, timezone) or resolve_valid_from(
        _sentence(text, match), occurred_at, timezone
    )
    return learning if day is None else learning.model_copy(update={"valid_from": day})


class FakeExtractor(Extractor):
    """Rule-based `Extractor`; deterministic, offline, no dependencies.

    Args:
        rules: the rules to apply, in order. None selects `default_rules`.
    """

    model_id = "fake-rules@1"

    def __init__(self, rules: list[Rule] | None = None) -> None:
        self._rules = default_rules() if rules is None else rules

    async def extract(
        self,
        summary: str,
        episodes: list[str],
        known_entities: list[str],
        *,
        predicates: list[str] | None = None,
        occurred_at: datetime | None = None,
        timezone: str = DEFAULT_TIMEZONE,
    ) -> ExtractionResult:
        """Apply every rule to summary + episodes; drop off-list predicates.

        With `occurred_at`, a learning with no `valid_from` whose sentence holds
        a relative date (yesterday, dün, next Monday, ...) gets `valid_from` set
        to the start of that day in `timezone`, resolved against `occurred_at`
        and never the wall clock. Without `occurred_at` nothing is resolved.

        `predicates` None uses the built-in default list; learnings with a
        predicate outside the active list are dropped (procedure learnings
        have no predicate and are always kept). `known_entities` is accepted
        for protocol compatibility; the rules are text-driven.
        """
        from .schemas import DEFAULT_PREDICATES

        allowed = set(DEFAULT_PREDICATES) if predicates is None else set(predicates)
        text = "\n".join([summary, *episodes])
        learnings: list[Learning] = []
        entities: dict[str, ExtractedEntity] = {}
        seen: set[tuple[str, str | None]] = set()

        for rule in self._rules:
            for match in rule.pattern.finditer(text):
                built_entities, built_learnings = rule.build(match)
                kept = [
                    learning
                    for learning in built_learnings
                    if learning.predicate is None or learning.predicate in allowed
                ]
                if not kept:
                    continue
                for learning in kept:
                    learning = _dated(learning, text, match, occurred_at, timezone)
                    key = (learning.statement, learning.predicate)
                    if learning.statement and key not in seen:
                        seen.add(key)
                        learnings.append(learning)
                for entity in built_entities:
                    entities.setdefault(entity.name, entity)

        return ExtractionResult(
            entities=list(entities.values()), learnings=learnings, model_id=self.model_id
        )


__all__ = ["FakeExtractor", "Rule", "default_rules", "fact_builder", "procedure_builder"]
