"""The enforcement checks the HTTP layer runs (ADR-0011), each raising ValidationFailed (422).

Messages name the policy key and the limit, never the input (it may be memory content).
"""

from __future__ import annotations

from archive.config import Settings
from archive.errors import ValidationFailed
from archive.policy import store


async def check_chars(key: str, text: str, what: str, settings: Settings | None = None) -> None:
    limit = await store.get(key, settings=settings)
    if len(text) > limit:
        raise ValidationFailed(f"{what} is {len(text)} characters; the limit is {limit} ({key})")


async def check_words(key: str, text: str, what: str, settings: Settings | None = None) -> None:
    limit = await store.get(key, settings=settings)
    words = len(text.split())
    if words > limit:
        raise ValidationFailed(f"{what} has {words} words; the limit is {limit} ({key})")


async def check_at_most(
    key: str, value: int | None, what: str, settings: Settings | None = None
) -> None:
    if value is None:
        return
    limit = await store.get(key, settings=settings)
    if value > limit:
        raise ValidationFailed(f"{what} is {value}; the limit is {limit} ({key})")


async def check_task_id(task_id: str | None, settings: Settings | None = None) -> None:
    """Refuse a task id with a forbidden character or a forbidden name (safe in web addresses)."""
    if task_id is None:
        return
    if any(ord(c) < 32 or ord(c) == 127 for c in task_id):  # not a policy: NUL breaks Postgres text
        raise ValidationFailed("task id may not contain control characters")
    chars = await store.get("ids.forbidden_task_id_chars", settings=settings)
    for bad in chars:
        if bad in task_id:
            raise ValidationFailed(f"task id may not contain {bad!r} (ids.forbidden_task_id_chars)")
    if task_id in await store.get("ids.forbidden_task_ids", settings=settings):
        raise ValidationFailed("this task id is not allowed (ids.forbidden_task_ids)")
