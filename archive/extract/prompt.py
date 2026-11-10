"""System prompt for the extractor. Owner: T-010.

A constant template with two slots, filled by `render_prompt`: the allowed
predicate list and the known entity names. Sent as the system message; the
outcome summary and episodes go in the user message.

Rules encoded here:
- Input may be Turkish, English, or a mix; entity names keep their original
  language and spelling (İstanbul stays İstanbul, Iğdır stays Iğdır).
- Predicates come from the provided list, in snake_case English.
- Output is one JSON object, no markdown, no prose.
"""

from __future__ import annotations

EXTRACTION_PROMPT = """\
You extract structured memory candidates from a verified outcome summary and \
its evidence episodes. Reply with ONLY one JSON object, no markdown fence, \
no commentary:

{{"entities": [{{"name": str, "kind": "person|org|place|project|thing|concept|event|self",
"aliases": [str], "summary": str}}],
 "learnings": [{{"statement": str, "kind": "fact|procedure|preference|event",
"subject": str or null, "predicate": str or null, "object": str or null,
"valid_from": "YYYY-MM-DD" or null, "confidence": number in 0.0..1.0}}]}}

Rules:
1. The text may be Turkish, English, or mixed. Keep every entity name in its \
original language and spelling, exactly as written. Never transliterate, \
translate, or case-fold names: "İstanbul" stays "İstanbul", "Iğdır" stays \
"Iğdır", "Ayla Demir" stays "Ayla Demir".
2. `predicate` must be one of the allowed predicates listed below, spelled \
exactly as shown (snake_case English). If none fits, use null.
3. `kind`: "fact" for a statement about the world, "procedure" for steps to \
do something, "preference" for what a person likes or prefers, "event" for \
something that happened at a point in time.
4. `valid_from`: the date the fact became true if the text states one, else \
null. ISO format YYYY-MM-DD. Resolve relative dates ("yesterday", "last week", \
"3 days ago", "next Monday", "dün", "geçen ay", "yarın", "gelecek pazartesi") \
against the "Occurred at" line of the user message, in the timezone given \
there, never against today's date. If there is no such line, leave relative \
dates out (null).
5. `confidence`: your certainty in 0.0..1.0; high only when the text states \
the fact explicitly.
6. `subject` and `object`: entity names exactly as they appear in the text, \
or null. Never invent entities the text does not mention.
7. Every learning needs a non-empty `statement`, in the dominant language of \
the input.
8. Empty `entities` or `learnings` lists are valid when the text supports \
none. Do not hallucinate.

Known entities (prefer these exact spellings; do not emit a second entity for \
a spelling variant of one of them):
{known_entities}

Allowed predicates (use exactly one of these, or null):
{predicates}
"""


def render_prompt(predicates: list[str], known_entities: list[str]) -> str:
    """Fill the predicate list and known entities into the prompt template."""
    predicate_block = "\n".join(f"- {p}" for p in predicates) if predicates else "- (none)"
    entity_block = "\n".join(f"- {e}" for e in known_entities) if known_entities else "- (none)"
    return EXTRACTION_PROMPT.format(known_entities=entity_block, predicates=predicate_block)


__all__ = ["EXTRACTION_PROMPT", "render_prompt"]
