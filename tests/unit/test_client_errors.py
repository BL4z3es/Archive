"""Client error mapping over httpx.MockTransport (no network, no db)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest

from archive.client import ArchiveClient, JobNotFound, Unauthorized
from archive.contracts import ConsolidateRequest, ForgetRequest
from archive.errors import (
    ERRORS_BY_CODE,
    ArchiveError,
    BudgetExceeded,
    NotConfirmed,
    TenantNotFound,
    ValidationFailed,
    WorkingSetNotFound,
)

NOW = datetime.now(UTC)
PID = "p1"
BASE = "http://archive.test"


def client_with(handler: httpx.MockTransport) -> ArchiveClient:
    return ArchiveClient(
        BASE, "tok", transport=handler, retry_backoff=0
    )  # fmt: skip


def body_responder(body: dict, status: int = 400):
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    return handler


@pytest.mark.parametrize(
    ("code", "cls"),
    [
        ("tenant_not_found", TenantNotFound),
        ("validation_failed", ValidationFailed),
        ("not_confirmed", NotConfirmed),
        ("working_set_not_found", WorkingSetNotFound),
        ("budget_exceeded", BudgetExceeded),
        ("archive_error", ArchiveError),
    ],
)
async def test_known_code_maps_to_errors_exception(code, cls):
    c = client_with(httpx.MockTransport(body_responder({"error": code, "message": "boom"})))
    async with c:
        brain = c.for_person(PID)
        with pytest.raises(cls, match="boom"):
            await brain.recall(type("Q", (), {"model_dump": lambda self, **k: {}})())


async def test_unknown_code_maps_to_archive_error():
    c = client_with(httpx.MockTransport(body_responder({"error": "whatever", "message": "x"})))
    async with c:
        with pytest.raises(ArchiveError):
            await c.for_person(PID).signal(type("S", (), {"model_dump": lambda self, **k: {}})())


async def test_501_names_the_task():
    c = client_with(
        httpx.MockTransport(body_responder({"error": "not_implemented", "message": "x",
                                            "task": "T-018"}, 501))
    )  # fmt: skip
    async with c:
        with pytest.raises(NotImplementedError, match="T-018"):
            await c.for_person(PID).consolidate(ConsolidateRequest())


async def test_401_maps_to_client_unauthorized():
    c = client_with(
        httpx.MockTransport(body_responder({"error": "unauthorized", "message": "bad token"}, 401))
    )
    async with c:
        with pytest.raises(Unauthorized):
            await c.for_person(PID).log_episode(
                type("E", (), {"model_dump": lambda self, **k: {}})()
            )


async def test_non_json_error_body_maps_to_archive_error():
    c = client_with(httpx.MockTransport(lambda r: httpx.Response(500, text="gateway exploded")))
    async with c:
        with pytest.raises(ArchiveError, match="HTTP 500"):
            await c.for_person(PID).get_working_set("t")


async def test_entity_404_not_found_returns_none():
    c = client_with(
        httpx.MockTransport(body_responder({"error": "not_found", "message": "no entity"}, 404))
    )
    async with c:
        assert await c.for_person(PID).entity("Ghost") is None


async def test_latest_consolidation_404_not_found_returns_none():
    c = client_with(
        httpx.MockTransport(body_responder({"error": "not_found", "message": "no run yet"}, 404))
    )
    async with c:
        assert await c.for_person(PID).latest_consolidation() is None


async def test_entity_other_404_code_still_raises():
    c = client_with(
        httpx.MockTransport(body_responder({"error": "tenant_not_found", "message": "x"}, 404))
    )
    async with c:
        with pytest.raises(TenantNotFound):
            await c.for_person(PID).entity("Ghost")


async def test_job_not_found_maps_to_client_exception():
    c = client_with(
        httpx.MockTransport(body_responder({"error": "job_not_found", "message": "no job"}, 404))
    )
    async with c:
        with pytest.raises(JobNotFound) as excinfo:
            await c.for_person(PID).commit_status(uuid4())
    assert excinfo.value.code == "job_not_found" and excinfo.value.http_status == 404


async def test_every_errors_by_code_class_is_reachable():
    """Any code the server can send must come back as its own class."""
    for code, cls in ERRORS_BY_CODE.items():
        c = client_with(
            httpx.MockTransport(body_responder({"error": code, "message": "m", "task": "T-019"}))
        )
        async with c:
            with pytest.raises((cls, NotImplementedError)):
                await c.for_person(PID).forget(ForgetRequest(memory_ids=[uuid4()], confirmed=True))
