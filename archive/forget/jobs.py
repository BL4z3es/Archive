"""`forget` job handler (archive.worker calls this, then `jobs.complete`).

Payload: the ForgetRequest as JSON. `handle` validates it and runs the
single-transaction delete of `archive.forget.core.run`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from psycopg import AsyncConnection

from archive.contracts import ForgetRequest
from archive.errors import ValidationFailed
from archive.forget import core

if TYPE_CHECKING:
    from archive.core import TenantArchive


async def handle(
    conn: AsyncConnection, payload: dict[str, Any], *, tenant: TenantArchive
) -> dict[str, Any]:
    if payload.get("redacted"):  # this forget already ran; its text_match is gone
        return {"selector_hash": payload.get("selector_hash"), "counts": {}, "already_done": True}
    try:
        request = ForgetRequest.model_validate(payload)
    except Exception as exc:
        name = type(exc).__name__
        raise ValidationFailed(f"forget payload is not a ForgetRequest: {name}") from None
    if not request.confirmed:
        raise ValidationFailed("forget job payload without confirmed=True")
    return await core.run(conn, request)
