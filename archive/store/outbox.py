"""Transactional outbox (ADR-0006): events written in the same transaction as the change.

Payloads carry ids and counts only, never content (invariant I8): `emit`
refuses a payload with a `text`, `content` or `statement` key at any depth.
"""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from archive.errors import ArchiveError

CONTENT_KEYS = frozenset({"text", "content", "statement"})


class OutboxPayloadError(ArchiveError):
    code = "outbox_payload_error"


def _has_content_key(value: Any) -> bool:
    if isinstance(value, dict):
        return any(k in CONTENT_KEYS or _has_content_key(v) for k, v in value.items())
    if isinstance(value, list):
        return any(_has_content_key(v) for v in value)
    return False


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [_jsonable(v) for v in value]
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return str(value)  # UUID, datetime


async def emit(conn: AsyncConnection, type_: str, payload: dict[str, Any]) -> int:
    if _has_content_key(payload):
        raise OutboxPayloadError(f"outbox payload for {type_} carries a content key (I8)")
    cur = await conn.execute(
        "INSERT INTO outbox_events (type, payload) VALUES (%s, %s) RETURNING id",
        (type_, Jsonb(_jsonable(payload))),
    )
    return (await cur.fetchone())[0]
