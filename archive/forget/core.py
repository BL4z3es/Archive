"""The forget (hard delete) transaction (RULES R5: this is the only DELETE path).

One job = one transaction under the tenant's commit lock, so a forget never
races a commit. Selectors (any combination, at least one is required by the
contract):

| Selector | Selects |
|---|---|
| `memory_ids` | those memories, and the fact behind a semantic one |
| `entity_ids` | the entities and merged duplicates, their facts, sole-ref memories |
| `text_match` | folded whole words (below): memories, facts, entity names, episodes |

`text_match` is folded (R15). The rules below are runtime policy keys (ADR-0011), read
when a forget is accepted and again when it runs: at least `forget.min_chars` folded
characters, not made only of `forget.stopwords`, and at most
`forget.max_memories_per_text_match` memories hit by the text itself. With
`forget.whole_words` (the default) it matches whole words of the folded text (`ankara` matches "Ankara'ya" and
"ANKARA", not "Ankaralı"; `can` does not match "cancel"), so a short or common
string cannot wipe a tenant. Beyond the rows it selects, every other copy of
the text is removed in the same transaction: working-set inline items are
deleted, working-set goals and state, entity summaries and attributes, and
feedback-signal payloads that contain it are blanked, and job payloads that
hold it are redacted (below).

Job payloads (`jobs.payload`) are the last copy of an outcome's text: a commit
job's payload is redacted to `{"redacted": true}` when it contains the text or
created a forgotten memory or fact; a queued commit job is also failed, so it
cannot re-insert what was forgotten. The forget job's own payload loses its
`text_match`: it is rewritten to `{"redacted": true, "confirmed": true,
"selector_hash": ...}`, and a re-run of such a payload is a no-op. Known gap: a
commit job already running when the forget starts holds its payload in memory
and waits for the commit lock, so it can still write its outcome after the
forget commits (BOARD Proposed).

Shared memories: with `entity_ids`, a memory that also cites a kept entity
survives (the contract forgets "memories that only reference it"); only the
forgotten id is removed from its `entity_ids`, so its text, and a consolidation
summary quoting it, may still name the entity. Use `text_match` to remove the
name everywhere.

The `kind = 'self'` entity is never deleted (invariant I6): an entity id that
resolves to it is dropped from the selection, so it forgets nothing. Unknown
ids are dropped the same way.

Dependencies of the selected rows are deleted with them: the semantic
memories of forgotten facts (`memories.fact_id` is a foreign key), the
working-set items referencing forgotten memories, and the embedding rows of
forgotten memories and entities in every registered embedder's `emb_*` and
`emb_*_entities` table.

Dangling pointers on surviving rows are repaired, not followed: a survivor
whose `superseded_by` points at a forgotten row gets the pointer cleared and
`status = 'retracted'` (I3 exempts retracted rows; `valid_to` is kept). A
retracted semantic memory and its fact mirror each other's status (I4), so
the retraction cascades between them. Forgotten entity ids are removed from
`memories.entity_ids` (duplicates merged into a forgotten entity are
forgotten with it, never revived), and deleted episode ids are removed
from `provenance.episode_ids`.
The `self` entity's row survives even when its facts would match.

Deleted rows: `working_set_items`, embedding rows, memories, facts, entities,
episodes, and provenance rows no surviving memory or fact references any more
(a provenance row shared with a surviving memory or fact is kept).

Episode rule (documented per the task contract): an episode is selected for
deletion when its `content_folded` contains `fold(text_match)`, or when only
forgotten memories cite it. If a surviving memory also cites a selected
episode, the row is kept but redacted instead: `content = '[FORGOTTEN]'`,
`content_folded = '[forgotten]'` (which is `fold` of the content, I9), and
`metadata = '{}'`; the generated `tsv` follows `content_folded`. Redaction
keeps the surviving citation resolvable while the content is gone.

The outbox event `memory.forgotten` carries counts per table and the
`selector_hash` only: never ids of content, never text (I8). The hash is
sha256 over the canonical selector JSON `{"memory_ids": [...], "entity_ids":
[...], "text_match": ...}` with id lists sorted as strings, keys sorted and
compact separators. Facts have no `statement_folded` column, so their
text_match runs as a scan with `fold` applied per row in Python; forget is a
rare, explicit, user-triggered operation, so the scan is acceptable.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql

from archive import policy
from archive.config import Settings
from archive.contracts import ForgetRequest
from archive.errors import ValidationFailed
from archive.graph.casefold import fold
from archive.store import outbox
from archive.store.locks import COMMIT_LOCK

REDACTED_CONTENT = "[FORGOTTEN]"
REDACTED_FOLDED = "[forgotten]"
REDACTED_PAYLOAD = {"redacted": True}


@dataclass(frozen=True)
class Rules:
    """The forget policy keys, read once per forget."""

    min_chars: int
    whole_words: bool
    stopwords: frozenset[str]  # folded
    max_memories: int


async def load_rules(settings: Settings | None = None) -> Rules:
    get = policy.get
    return Rules(
        min_chars=await get("forget.min_chars", settings=settings),
        whole_words=await get("forget.whole_words", settings=settings),
        stopwords=frozenset(fold(w) for w in await get("forget.stopwords", settings=settings)),
        max_memories=await get("forget.max_memories_per_text_match", settings=settings),
    )


def needle_of(text_match: str | None) -> str:
    return fold(text_match).strip() if text_match else ""


def check_needle(text_match: str | None, rules: Rules) -> None:
    """Refuse a text_match that is too short or only common words (422, no content echoed)."""
    if text_match is None:
        return
    needle = needle_of(text_match)
    if len(needle) < rules.min_chars:
        raise ValidationFailed(
            f"text_match must be at least {rules.min_chars} characters (forget.min_chars)"
        )
    words = re.findall(r"\w+", needle)
    if words and all(w in rules.stopwords for w in words):
        raise ValidationFailed("text_match is only common words (forget.stopwords)")


def word_pattern(needle: str, whole_words: bool = True) -> re.Pattern[str]:
    """Match of `needle` in folded text: whole words (Unicode word characters) by default."""
    if not whole_words:
        return re.compile(re.escape(needle))
    return re.compile(r"(?<!\w)" + re.escape(needle) + r"(?!\w)")


async def text_matched_memories(
    conn: AsyncConnection, needle: str, pattern: re.Pattern[str]
) -> set[UUID]:
    cur = await conn.execute(
        "SELECT id, text_folded FROM memories WHERE strpos(text_folded, %s) > 0", (needle,)
    )
    return {r[0] for r in await cur.fetchall() if pattern.search(r[1])}


def check_memory_cap(count: int, rules: Rules) -> None:
    if count > rules.max_memories:
        raise ValidationFailed(
            f"text_match matches {count} memories; the limit is {rules.max_memories} "
            "(forget.max_memories_per_text_match): narrow it or forget by id"
        )


@dataclass
class Selection:
    memory_ids: set[UUID] = field(default_factory=set)
    fact_ids: set[UUID] = field(default_factory=set)
    entity_ids: set[UUID] = field(default_factory=set)
    episodes_delete: set[UUID] = field(default_factory=set)
    episodes_redact: set[UUID] = field(default_factory=set)
    ws_items: set[UUID] = field(default_factory=set)
    ws_sets: set[str] = field(default_factory=set)
    entity_text: set[UUID] = field(default_factory=set)
    signals: set[UUID] = field(default_factory=set)


def selector_hash(request: ForgetRequest) -> str:
    """sha256 of the canonical selector JSON (sorted id strings, compact separators)."""
    canonical = {
        "memory_ids": sorted(str(i) for i in request.memory_ids),
        "entity_ids": sorted(str(i) for i in request.entity_ids),
        "text_match": request.text_match,
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


async def _ids(cur) -> set[UUID]:
    return {r[0] for r in await cur.fetchall()}


async def _sole_ref_memories(
    conn: AsyncConnection, entity_ids: set[UUID], fact_ids: set[UUID]
) -> set[UUID]:
    """Memories whose fact is forgotten, or whose referenced entities are all forgotten."""
    out: set[UUID] = set()
    if fact_ids:
        out |= await _ids(
            await conn.execute("SELECT id FROM memories WHERE fact_id = ANY(%s)", (list(fact_ids),))
        )
    if entity_ids:
        ents = list(entity_ids)
        out |= await _ids(
            await conn.execute(
                "SELECT id FROM memories WHERE entity_ids && %s AND entity_ids <@ %s",
                (ents, ents),
            )
        )
    return out


async def _matching(conn: AsyncConnection, query: str, pattern: re.Pattern[str]) -> set[Any]:
    """Ids of rows whose text columns (all but the first, folded here) match `pattern`."""
    out: set[Any] = set()
    for row in await (await conn.execute(query)).fetchall():
        if any(v and pattern.search(fold(v)) for v in row[1:]):
            out.add(row[0])
    return out


async def _select(conn: AsyncConnection, request: ForgetRequest, rules: Rules) -> Selection:
    sel = Selection(memory_ids=set(request.memory_ids), entity_ids=set(request.entity_ids))
    needle = needle_of(request.text_match)
    pattern = word_pattern(needle, rules.whole_words) if needle else None
    if pattern is not None:
        cur = await conn.execute(
            "SELECT id, name_folded, aliases_folded FROM entities WHERE kind <> 'self'"
        )
        for eid, name, aliases in await cur.fetchall():
            if pattern.search(name) or any(pattern.search(a) for a in aliases):
                sel.entity_ids.add(eid)
    if sel.entity_ids:
        # unknown ids and the self entity (I6) forget nothing
        sel.entity_ids = await _ids(
            await conn.execute(
                "SELECT id FROM entities WHERE id = ANY(%s) AND kind <> 'self'",
                (list(sel.entity_ids),),
            )
        )
    while sel.entity_ids:  # duplicates merged into a forgotten entity go with it
        more = await _ids(
            await conn.execute(
                "SELECT id FROM entities WHERE merged_into = ANY(%s) AND NOT (id = ANY(%s)) "
                "AND kind <> 'self'",
                (list(sel.entity_ids), list(sel.entity_ids)),
            )
        )
        if not more:
            break
        sel.entity_ids |= more
    if sel.entity_ids:
        ents = list(sel.entity_ids)
        sel.fact_ids |= await _ids(
            await conn.execute(
                "SELECT id FROM facts WHERE subject_id = ANY(%s) OR object_id = ANY(%s)",
                (ents, ents),
            )
        )
    if pattern is not None:
        hit = await text_matched_memories(conn, needle, pattern)
        check_memory_cap(len(hit), rules)
        sel.memory_ids |= hit
        sel.fact_ids |= await _matching(conn, "SELECT id, statement FROM facts", pattern)
        sel.ws_items = await _matching(
            conn,
            "SELECT id, inline_text FROM working_set_items WHERE inline_text IS NOT NULL",
            pattern,
        )
        sel.ws_sets = await _matching(
            conn, "SELECT task_id, goal, state::text FROM working_sets", pattern
        )
        sel.entity_text = await _matching(
            conn, "SELECT id, summary, attributes::text FROM entities", pattern
        )
        sel.signals = await _matching(
            conn, "SELECT id, payload::text FROM feedback_signals", pattern
        )
    if sel.memory_ids:  # the fact behind a forgotten semantic memory goes too
        sel.fact_ids |= await _ids(
            await conn.execute(
                "SELECT fact_id FROM memories WHERE id = ANY(%s) AND fact_id IS NOT NULL",
                (list(sel.memory_ids),),
            )
        )
    if sel.fact_ids:
        sel.memory_ids |= await _ids(
            await conn.execute(
                "SELECT id FROM memories WHERE fact_id = ANY(%s)", (list(sel.fact_ids),)
            )
        )
    if sel.entity_ids or sel.fact_ids:
        sel.memory_ids |= await _sole_ref_memories(conn, sel.entity_ids, sel.fact_ids)
    await _select_episodes(conn, sel, pattern)
    return sel


async def _select_episodes(
    conn: AsyncConnection, sel: Selection, pattern: re.Pattern[str] | None
) -> None:
    """Delete episodes that match the needle or are cited only by forgotten
    memories; redact those a surviving memory also cites (module docstring)."""
    forgotten = sel.memory_ids
    citing: dict[UUID, set[UUID]] = {}
    cur = await conn.execute("SELECT id, episode_ids FROM memories WHERE episode_ids <> '{}'")
    for mid, eids in await cur.fetchall():
        for eid in eids:
            citing.setdefault(eid, set()).add(mid)
    cur = await conn.execute("SELECT id, content_folded, metadata::text FROM episodes")
    for eid, content_folded, metadata in await cur.fetchall():
        citer = citing.get(eid, set())
        by_surviving = bool(citer - forgotten)
        matches = pattern is not None and bool(
            pattern.search(content_folded) or pattern.search(fold(metadata))
        )
        if not (matches or citer & forgotten):
            continue
        if by_surviving:  # a surviving memory still cites it: redact, keep the row
            sel.episodes_redact.add(eid)
        else:
            sel.episodes_delete.add(eid)


async def _repair_supersession(conn: AsyncConnection, mem: list[UUID], facts: list[UUID]) -> None:
    """Clear dangling `superseded_by` pointers on survivors (I3) and mirror the
    new `retracted` status between facts and their semantic memories (I4)."""
    cur = await conn.execute(
        "UPDATE facts SET superseded_by = NULL, status = 'retracted' "
        "WHERE superseded_by = ANY(%s) AND NOT (id = ANY(%s)) RETURNING id",
        (facts, facts),
    )
    retracted_facts = [r[0] for r in await cur.fetchall()]
    cur = await conn.execute(
        "UPDATE memories SET superseded_by = NULL, status = 'retracted' "
        "WHERE superseded_by = ANY(%s) AND NOT (id = ANY(%s)) RETURNING kind, fact_id",
        (mem, mem),
    )
    for kind, fact_id in await cur.fetchall():
        if kind == "semantic" and fact_id is not None:
            cur = await conn.execute(
                "UPDATE facts SET status = 'retracted' "
                "WHERE id = %s AND NOT (id = ANY(%s)) AND status <> 'retracted' RETURNING id",
                (fact_id, facts),
            )
            retracted_facts.extend(r[0] for r in await cur.fetchall())
    if retracted_facts:
        await conn.execute(
            "UPDATE memories SET status = 'retracted' "
            "WHERE fact_id = ANY(%s) AND NOT (id = ANY(%s)) AND status <> 'retracted'",
            (retracted_facts, mem),
        )


async def _delete(conn: AsyncConnection, sel: Selection) -> dict[str, int]:
    counts: dict[str, int] = {}
    mem = list(sel.memory_ids)
    facts = list(sel.fact_ids)
    ent = list(sel.entity_ids)

    await _repair_supersession(conn, mem, facts)

    cur = await conn.execute(
        "DELETE FROM working_set_items WHERE memory_id = ANY(%s) OR id = ANY(%s)",
        (mem, list(sel.ws_items)),
    )
    counts["working_set_items"] = cur.rowcount
    cur = await conn.execute(
        "UPDATE working_sets SET goal = '', state = '{}' WHERE task_id = ANY(%s)",
        (list(sel.ws_sets),),
    )
    counts["working_sets_redacted"] = cur.rowcount
    cur = await conn.execute(
        "UPDATE entities SET summary = '', attributes = '{}' "
        "WHERE id = ANY(%s) AND NOT (id = ANY(%s))",
        (list(sel.entity_text), ent),
    )
    counts["entities_redacted"] = cur.rowcount
    cur = await conn.execute(
        "UPDATE feedback_signals SET payload = '{}' WHERE id = ANY(%s)", (list(sel.signals),)
    )
    counts["signals_redacted"] = cur.rowcount

    embeddings = 0
    cur = await conn.execute("SELECT table_name FROM embedders")
    for (table,) in await cur.fetchall():
        cur = await conn.execute(
            sql.SQL("DELETE FROM {} WHERE memory_id = ANY(%s)").format(sql.Identifier(table)),
            (mem,),
        )
        embeddings += cur.rowcount
        cur = await conn.execute(
            sql.SQL("DELETE FROM {} WHERE entity_id = ANY(%s)").format(
                sql.Identifier(table + "_entities")
            ),
            # a redacted survivor's vector was built from the old text: drop it too,
            # the reembed backfill rebuilds missing rows from what is left
            (ent + list(sel.entity_text),),
        )
        embeddings += cur.rowcount
    counts["embeddings"] = embeddings

    # repair survivors before the deletes clear the referenced rows
    if ent:
        await conn.execute(
            "UPDATE memories SET entity_ids = COALESCE(("
            "  SELECT array_agg(e) FROM unnest(memories.entity_ids) e WHERE NOT e = ANY(%s)"
            "), '{}') WHERE entity_ids && %s",
            (ent, ent),
        )
        # every duplicate merged into a forgotten entity was selected with it (_select)

    prov_ids: set[UUID] = set()
    if mem:
        prov_ids |= await _ids(
            await conn.execute(
                "SELECT DISTINCT provenance_id FROM memories WHERE id = ANY(%s)", (mem,)
            )
        )
    if facts:
        prov_ids |= await _ids(
            await conn.execute(
                "SELECT DISTINCT provenance_id FROM facts WHERE id = ANY(%s)", (facts,)
            )
        )

    cur = await conn.execute("DELETE FROM memories WHERE id = ANY(%s)", (mem,))
    counts["memories"] = cur.rowcount
    cur = await conn.execute("DELETE FROM facts WHERE id = ANY(%s)", (facts,))
    counts["facts"] = cur.rowcount
    cur = await conn.execute("DELETE FROM entities WHERE id = ANY(%s)", (ent,))
    counts["entities"] = cur.rowcount

    redact = list(sel.episodes_redact)
    gone = list(sel.episodes_delete)
    cur = await conn.execute(
        "UPDATE episodes SET content = %s, content_folded = %s, metadata = '{}' WHERE id = ANY(%s)",
        (REDACTED_CONTENT, REDACTED_FOLDED, redact),
    )
    counts["episodes_redacted"] = cur.rowcount
    if gone:
        await conn.execute(
            "UPDATE provenance SET episode_ids = COALESCE(("
            "  SELECT array_agg(e) FROM unnest(provenance.episode_ids) e WHERE NOT e = ANY(%s)"
            "), '{}') WHERE episode_ids && %s",
            (gone, gone),
        )
    cur = await conn.execute("DELETE FROM episodes WHERE id = ANY(%s)", (gone,))
    counts["episodes_deleted"] = cur.rowcount

    cur = await conn.execute(
        """
        DELETE FROM provenance p WHERE p.id = ANY(%s)
          AND NOT EXISTS (SELECT 1 FROM memories m WHERE m.provenance_id = p.id)
          AND NOT EXISTS (SELECT 1 FROM facts f WHERE f.provenance_id = p.id)
        """,
        (list(prov_ids),),
    )
    counts["provenance"] = cur.rowcount
    return counts


async def _redact_jobs(
    conn: AsyncConnection, request: ForgetRequest, sel: Selection, digest: str, rules: Rules
) -> int:
    """Remove the forgotten text from job payloads (module docstring)."""
    needle = needle_of(request.text_match)
    pattern = word_pattern(needle, rules.whole_words) if needle else None
    gone = {str(i) for i in sel.memory_ids | sel.fact_ids}
    redacted = 0
    cur = await conn.execute(
        "SELECT id, kind, status, payload::text, result FROM jobs WHERE NOT (payload ? 'redacted')"
    )
    for job_id, kind, status, payload, result in await cur.fetchall():
        if kind == "forget":
            text = json.loads(payload).get("text_match")
            if not (needle and text and needle_of(text) == needle):
                continue
            new = {"redacted": True, "confirmed": True, "selector_hash": digest}
            await conn.execute(
                "UPDATE jobs SET payload = %s, updated_at = now() WHERE id = %s",
                (json.dumps(new), job_id),
            )
            redacted += 1
            continue
        created = set()
        for key in ("created_memory_ids", "created_fact_ids"):
            created |= {str(i) for i in (result or {}).get(key, [])}
        if not ((pattern is not None and pattern.search(fold(payload))) or created & gone):
            continue
        if status == "queued":  # never let it re-insert what was just forgotten
            await conn.execute(
                "UPDATE jobs SET payload = %s, status = 'failed', lease_until = NULL, "
                "error = 'payload removed by forget', updated_at = now() WHERE id = %s",
                (json.dumps(REDACTED_PAYLOAD), job_id),
            )
        else:
            await conn.execute(
                "UPDATE jobs SET payload = %s, updated_at = now() WHERE id = %s",
                (json.dumps(REDACTED_PAYLOAD), job_id),
            )
        redacted += 1
    return redacted


async def run(conn: AsyncConnection, request: ForgetRequest) -> dict[str, Any]:
    """One transaction: select, delete, emit `memory.forgotten`. Returns counts + hash."""
    rules = await load_rules()
    check_needle(request.text_match, rules)
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (COMMIT_LOCK,))
        sel = await _select(conn, request, rules)
        counts = await _delete(conn, sel)
        digest = selector_hash(request)
        counts["jobs_redacted"] = await _redact_jobs(conn, request, sel, digest, rules)
        await outbox.emit(conn, "memory.forgotten", {"counts": counts, "selector_hash": digest})
    return {"selector_hash": digest, "counts": counts}
