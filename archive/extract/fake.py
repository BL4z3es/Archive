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
so Istanbul stays Istanbul and Istanbul stays Istanbul):

| Predicate | English pattern | Turkish pattern |
|---|---|---|
| lives_in | "X lives in Y", "X moved to Y" | "X Y'de yasiyor" (-da/-de/-ta/-te) |
| lives_in | | "X Y'ye tasindi" (-a/-e/-ya/-ye) |
| works_at | "X works at Y" | "X Y'de calisiyor" |
| likes | "X likes Y" | "X Y'yi seviyor" (-yi/-yi/-yu/-yu) |
| prefers | "X prefers Y" | (none) |
| procedure (predicate null) | "To <do something>, <steps>" at line start | same |

Turkish suffixes match both the apostrophe forms (Istanbul'da) and the bare
forms (Ankarada); the dative and accusative also accept the y-forms
(Ankara'ya, Ankarayi). Subject and object must be capitalized words (proper
nouns), except the object of likes/prefers, which may be any single word that
is not a stopword. Sentences no rule matches produce no learnings.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from archive.contracts import (
    EntityKind,
    ExtractedEntity,
    ExtractionResult,
    Extractor,
    Learning,
    LearningKind,
)

Build = Callable[[re.Match[str]], tuple[list[ExtractedEntity], list[Learning]]]
CONFIDENCE = 0.9

# A capitalized word, possibly multi-word: "Ayla", "Axiom AGI", "Istanbul".
_CAP = "[A-ZÇĞİÖŞÜ]"
_LOW = "[a-zçğıöşü]"
_NAME = rf"{_CAP}{_LOW}+(?:\s+{_CAP}{_LOW}+)*"
# Any single word, any case; likes/prefers objects may be common nouns.
_WORD = "[A-Za-zÇĞİÖŞÜçğıöşü]+"
_STOP = r"(?:to|the|a|an|and|of|in|at|on|for|with|bir|ve|ile|için)"
# Turkish case suffixes: apostrophe forms (Istanbul'da) and bare forms
# (Ankarada); dative/accusative also accept the y-forms (Ankara'ya, Ankarayi).
_LOCATIVE = r"(?:['’][dt][ae]|[dt][ae])"
_DATIVE = r"(?:['’]y?[ae]|y[ae])"
_ACCUSATIVE = r"(?:['’]y?[ıiuü]|y[ıiuü])"


def _statement(match: re.Match[str]) -> str:
    """The matched text as the statement, without trailing punctuation."""
    text = match.group(0).strip()
    return text[:-1] if text and text[-1] in ".!?" else text


def fact_builder(
    predicate: str, kind: LearningKind, subject_kind: EntityKind, object_kind: EntityKind
) -> Build:
    """Builder for two-entity facts: subject, object, statement, confidence."""

    def build(match: re.Match[str]) -> tuple[list[ExtractedEntity], list[Learning]]:
        subject = match.group("subject").strip()
        obj = match.group("object").strip()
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
) -> Rule:
    return Rule(
        pattern=re.compile(pattern),
        build=fact_builder(predicate, kind, subject_kind, object_kind),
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
            rf"(?P<subject>{_NAME})\s+(?P<object>{_NAME}){_LOCATIVE}\s+yaşıyor\b",
            "lives_in",
            fact,
            person,
            place,
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME})\s+(?P<object>{_NAME}){_DATIVE}\s+taşındı\b",
            "lives_in",
            fact,
            person,
            place,
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME})\s+works?\s+at\s+(?P<object>{_NAME})\b",
            "works_at",
            fact,
            person,
            org,
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME})\s+(?P<object>{_NAME}){_LOCATIVE}\s+çalışıyor\b",
            "works_at",
            fact,
            person,
            org,
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME})\s+likes?\s+(?P<object>(?!{_STOP}\b){_WORD})",
            "likes",
            pref,
            person,
            thing,
        ),
        _fact_rule(
            rf"(?P<subject>{_NAME})\s+(?P<object>{_WORD}){_ACCUSATIVE}\s+seviyor\b",
            "likes",
            pref,
            person,
            thing,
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
    ) -> ExtractionResult:
        """Apply every rule to summary + episodes; drop off-list predicates.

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
