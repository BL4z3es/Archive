"""Re-hydration: the ContextPack injected on every model handoff (ARCHITECTURE §7).

Sections, in this order in the output: task, pinned, recent, facts,
procedures, open. The budget is filled by priority instead: the task header
and pinned items first (pinned are never dropped: if they alone do not fit,
BudgetExceeded), then facts, recent episodes, procedures, open conflicts,
each item whole or not at all.

Facts and procedures: first the current semantic/procedural memories already
recalled into the task's working set (by score), then those the goal (or
`recall_query`) recalls; pinned items appear only under Pinned.

Deterministic: the same database state and request give byte-identical
`content` (no scores, timings or ids in the text; stable ordering; JSON sections
in §7 order, nested `state` with sorted keys). Rehydrate is a read: it does not add
to the working set.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from archive.contracts import ContextPack, RecallQuery, RehydrateRequest, TokenCounter
from archive.episodes.service import recent_for_task
from archive.errors import BudgetExceeded
from archive.recall import service as recall_service
from archive.tokens import CharEstimateCounter

if TYPE_CHECKING:
    from uuid import UUID

    from archive.core import TenantArchive

ORDER = ("task", "pinned", "recent", "facts", "procedures", "open")
PRIORITY = ("task", "pinned", "facts", "recent", "procedures", "open")
TITLES = {
    "task": "Task",
    "pinned": "Pinned",
    "recent": "Recent",
    "facts": "Facts",
    "procedures": "Procedures",
    "open": "Open conflicts",
}
RECENT_EPISODES = 10
RECALL_K = 20


@dataclass
class Item:
    text: str
    source: UUID | None = None


@dataclass
class Draft:
    fmt: str
    sections: dict[str, list[Item]] = field(default_factory=lambda: {s: [] for s in ORDER})

    def render(self) -> str:
        if self.fmt == "json":
            data = {s: [i.text for i in items] for s, items in self.sections.items() if items}
            # sections stay in §7 order (dict insertion order); no sort_keys at the top level
            return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        parts = []
        for s in ORDER:
            items = self.sections[s]
            if items:
                body = "\n".join(i.text if s == "task" else f"- {i.text}" for i in items)
                parts.append(f"## {TITLES[s]}\n{body}")
        return "\n\n".join(parts)


def _one_line(text: str) -> str:
    return " ".join(text.split())


async def _open_conflicts(tenant: TenantArchive, entity_ids: list[UUID]) -> list[Item]:
    if not entity_ids:
        return []
    async with tenant.pool.connection() as conn:
        cur = await conn.execute(
            "SELECT id, statement FROM facts WHERE status = 'active' AND valid_to IS NULL "
            "AND conflict_group IS NOT NULL AND (subject_id = ANY(%s) OR object_id = ANY(%s)) "
            "ORDER BY conflict_group, statement, id",
            (entity_ids, entity_ids),
        )
        return [Item(_one_line(r[1]), r[0]) for r in await cur.fetchall()]


async def _candidates(tenant: TenantArchive, req: RehydrateRequest) -> dict[str, list[Item]]:
    ws = await tenant.get_working_set(req.task_id)
    header = [Item(f"Goal: {_one_line(ws.goal) or '(none)'}")]
    if ws.state:
        header.append(Item("State: " + json.dumps(ws.state, sort_keys=True, ensure_ascii=False)))
    pinned = [Item(_one_line(i.text), i.memory_id) for i in ws.items if i.pinned]
    episodes = await recent_for_task(tenant, req.task_id, RECENT_EPISODES)
    recent = [
        Item(
            f"{e.occurred_at.isoformat(timespec='minutes')} {e.source}: {_one_line(e.content)}",
            e.id,
        )
        for e in episodes
    ]
    query = (req.recall_query or ws.goal or "").strip()
    facts: list[Item] = []
    procedures: list[Item] = []
    entity_ids: list[UUID] = []
    pinned_ids = {i.memory_id for i in ws.items if i.pinned and i.memory_id}
    seen: set[UUID] = set(pinned_ids)
    # memories recalled into this task's working set come first (by their score),
    # current ones only; superseded ones (e.g. recalled before a move) are left out
    placed = [
        i
        for i in sorted(ws.items, key=lambda i: (-i.score, i.added_at))
        if i.memory_id and not i.pinned and i.inherited_from is None
    ]
    if placed:
        async with tenant.pool.connection() as conn:
            cur = await conn.execute(
                "SELECT id, kind, text, entity_ids FROM memories WHERE id = ANY(%s) "
                "AND status = 'active' AND valid_to IS NULL",
                ([i.memory_id for i in placed],),
            )
            current = {r[0]: r for r in await cur.fetchall()}
        for item in placed:
            row = current.get(item.memory_id)
            if row is None or row[1] not in ("semantic", "procedural"):
                continue
            (facts if row[1] == "semantic" else procedures).append(Item(_one_line(row[2]), row[0]))
            seen.add(row[0])
            entity_ids.extend(e for e in row[3] if e not in entity_ids)
    if query:
        for kind, bucket in (("semantic", facts), ("procedural", procedures)):
            # one recall per kind, so many facts cannot crowd procedures out; a read:
            # no access-count bump (consolidation decay must not see rehydrate as use)
            result = await recall_service.recall(
                tenant, RecallQuery(text=query, k=RECALL_K, kinds=[kind]), bump_access=False
            )
            for m in result.memories:
                if m.id in seen:
                    continue
                seen.add(m.id)
                bucket.append(Item(_one_line(m.text), m.id))
                entity_ids.extend(e for e in m.entity_ids if e not in entity_ids)
    return {
        "task": header,
        "pinned": pinned,
        "recent": recent,
        "facts": facts,
        "procedures": procedures,
        "open": await _open_conflicts(tenant, entity_ids),
    }


async def rehydrate(
    tenant: TenantArchive, req: RehydrateRequest, counter: TokenCounter | None = None
) -> ContextPack:
    counter = counter or tenant.counter or CharEstimateCounter()
    candidates = await _candidates(tenant, req)
    draft = Draft(req.format)
    draft.sections["task"] = candidates["task"]
    draft.sections["pinned"] = candidates["pinned"]
    if counter.count(draft.render()) > req.token_budget:
        raise BudgetExceeded("the task header and pinned items alone exceed the token budget")
    for section in PRIORITY[2:]:
        for item in candidates[section]:
            draft.sections[section].append(item)
            if counter.count(draft.render()) > req.token_budget:
                draft.sections[section].pop()  # whole items only
    content = draft.render()
    sections = {}
    for s in ORDER:
        if draft.sections[s]:
            alone = Draft(req.format)
            alone.sections[s] = draft.sections[s]
            sections[s] = counter.count(alone.render())
    sources: list[Any] = []
    for s in ORDER:
        for item in draft.sections[s]:
            if item.source is not None and item.source not in sources:
                sources.append(item.source)
    return ContextPack(
        task_id=req.task_id,
        format=req.format,
        content=content,
        sections=sections,
        tokens=counter.count(content),
        source_ids=sources,
    )
