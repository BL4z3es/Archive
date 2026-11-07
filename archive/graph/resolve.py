"""EntityResolver: map a surface name to an entity (ARCHITECTURE §4 step 5).

Order: self alias -> exact (folded name or folded alias) -> pg_trgm similarity
>= `resolve_trgm_threshold` -> embedding similarity of the entity vector >=
`resolve_vector_threshold` -> new entity. The optional LLM tie-break is not
used in M1 (no LLM on this path without a configured extractor; ADR-0007).
A fuzzy match records the new surface form as an alias. Kinds must agree
exactly for fuzzy (trigram, vector) matches; an exact folded name or alias
match may also join a generic `thing`, which then takes the specific kind.
Entity vectors are written with `embed_documents` (as `reembed` does) and
searched with `embed_query`.

Runs inside the commit transaction, under the tenant's commit lock, so two
commits never create the same entity twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from psycopg import AsyncConnection

from archive.contracts import Embedder
from archive.embed import registry
from archive.graph.casefold import fold

SELF_ALIASES = frozenset(fold(x) for x in ("self", "me", "I", "myself", "ben", "user", "kendim"))


@dataclass
class Resolved:
    id: UUID
    created: bool
    method: str  # self | exact | trigram | vector | new


def _kinds_agree(a: str, b: str, *, fuzzy: bool = False) -> bool:
    """Exact name matches may cross from or to the generic `thing`; fuzzy ones may not.

    A fuzzy match across kinds would let a place swallow a person with a similar
    name ("Denizli" into "Deniz", trigram 0.56) and keep the wrong alias forever.
    """
    if fuzzy:
        return a == b
    return a == b or "thing" in (a, b)


class EntityResolver:
    def __init__(
        self,
        conn: AsyncConnection,
        embedder: Embedder,
        record: registry.EmbedderRecord,
        trgm_threshold: float,
        vector_threshold: float,
    ) -> None:
        self.conn = conn
        self.embedder = embedder
        self.record = record
        self.trgm_threshold = trgm_threshold
        self.vector_threshold = vector_threshold
        self.created: list[UUID] = []

    async def resolve(self, name: str, kind: str = "thing") -> Resolved:
        folded = fold(name.strip())
        if folded in SELF_ALIASES:
            return Resolved(await self.self_id(), False, "self")
        for step, method in ((self.exact, "exact"), (self.trigram, "trigram")):
            hit = await step(folded, kind)
            if hit:
                if method == "exact":
                    await self.refine_kind(hit, kind)
                else:
                    await self.add_alias(hit, name)
                return Resolved(hit, False, method)
        hit = await self.vector(await self.embedder.embed_query(name), kind)
        if hit:
            await self.add_alias(hit, name)
            return Resolved(hit, False, "vector")
        [doc_vec] = await self.embedder.embed_documents([name.strip()])
        return Resolved(await self.create(name, kind, doc_vec), True, "new")

    async def refine_kind(self, entity_id: UUID, kind: str) -> None:
        """A generic `thing` takes the first specific kind it is seen with."""
        if kind not in ("thing", "self"):
            await self.conn.execute(
                "UPDATE entities SET kind = %s, updated_at = now() "
                "WHERE id = %s AND kind = 'thing'",
                (kind, entity_id),
            )

    async def self_id(self) -> UUID:
        cur = await self.conn.execute("SELECT id FROM entities WHERE kind = 'self' LIMIT 1")
        row = await cur.fetchone()
        if row:
            return row[0]
        [vec] = await self.embedder.embed_documents(["self"])
        return await self.create("self", "self", vec)

    async def exact(self, folded: str, kind: str) -> UUID | None:
        cur = await self.conn.execute(
            "SELECT id, kind FROM entities WHERE merged_into IS NULL AND kind <> 'self' "
            "AND (name_folded = %s OR %s = ANY(aliases_folded)) ORDER BY created_at",
            (folded, folded),
        )
        for eid, ekind in await cur.fetchall():
            if _kinds_agree(ekind, kind):
                return eid
        return None

    async def trigram(self, folded: str, kind: str) -> UUID | None:
        cur = await self.conn.execute(
            "SELECT id, kind FROM entities WHERE merged_into IS NULL AND kind = %s "
            "AND similarity(name_folded, %s) >= %s "
            "ORDER BY similarity(name_folded, %s) DESC, created_at LIMIT 5",
            (kind, folded, self.trgm_threshold, folded),
        )
        for eid, ekind in await cur.fetchall():
            if _kinds_agree(ekind, kind, fuzzy=True):
                return eid
        return None

    async def vector(self, vec: list[float], kind: str) -> UUID | None:
        hits = await registry.nearest(self.conn, self.record, self.embedder, vec, 25, entities=True)
        for eid, distance in hits:
            if 1.0 - distance < self.vector_threshold:
                break
            cur = await self.conn.execute(
                "SELECT kind FROM entities WHERE id = %s AND merged_into IS NULL "
                "AND kind <> 'self'",
                (eid,),
            )
            row = await cur.fetchone()
            if row and _kinds_agree(row[0], kind, fuzzy=True):
                return eid
        return None

    async def create(self, name: str, kind: str, vec: list[float]) -> UUID:
        cur = await self.conn.execute(
            "INSERT INTO entities (kind, canonical_name, name_folded) VALUES (%s, %s, %s) "
            "RETURNING id",
            (kind, name.strip(), fold(name.strip())),
        )
        eid = (await cur.fetchone())[0]
        await registry.write_vectors(self.conn, self.record, [eid], [vec], entities=True)
        self.created.append(eid)
        return eid

    async def add_alias(self, entity_id: UUID, name: str) -> None:
        await self.conn.execute(
            "UPDATE entities SET aliases = aliases || %s::text, "
            "aliases_folded = aliases_folded || %s::text, updated_at = now() "
            "WHERE id = %s AND NOT (%s = ANY(aliases_folded)) AND name_folded <> %s",
            (name.strip(), fold(name.strip()), entity_id, fold(name.strip()), fold(name.strip())),
        )
