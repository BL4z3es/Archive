"""Contract tests: every case runs against the library and against HTTP (ADR-0008).

`surface` is either the TenantArchive itself or `HttpBrain`, an adapter with
the same method names that goes through archive.api over an in-process ASGI
transport. Commit jobs are drained by the test (workers=0) on both surfaces.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import httpx
import pytest

from archive import Archive
from archive.api.app import create_app
from archive.contracts import (
    CommitAccepted,
    CommitStatus,
    EpisodeIn,
    EpisodeRef,
    FeedbackSignalIn,
    RecallQuery,
    RecallResult,
    SignalRef,
    VerifiedOutcome,
    WorkingSet,
    WorkingSetAdd,
    WorkingSetOpen,
)
from archive.embed import FakeEmbedder
from archive.errors import ERRORS_BY_CODE, ArchiveError

TOKEN = "contract-token"


class HttpBrain:
    def __init__(self, client: httpx.AsyncClient, pid: str, tenant: Any) -> None:
        self.c = client
        self.base = f"/v1/persons/{pid}"
        self.tenant = tenant  # for draining jobs only

    async def _req(self, method: str, path: str, body: Any = None) -> Any:
        payload = body.model_dump(mode="json") if body is not None else None
        r = await self.c.request(method, self.base + path, json=payload)
        if r.status_code >= 400:
            data = r.json()
            raise ERRORS_BY_CODE.get(data.get("error"), ArchiveError)(data.get("message", ""))
        return r.json() if r.content else None

    async def log_episode(self, e: EpisodeIn) -> EpisodeRef:
        return EpisodeRef.model_validate(await self._req("POST", "/episodes", e))

    async def commit(self, o: VerifiedOutcome) -> CommitAccepted:
        return CommitAccepted.model_validate(await self._req("POST", "/outcomes", o))

    async def commit_status(self, job_id: UUID) -> CommitStatus:
        return CommitStatus.model_validate(await self._req("GET", f"/jobs/{job_id}"))

    async def recall(self, q: RecallQuery) -> RecallResult:
        return RecallResult.model_validate(await self._req("POST", "/recall", q))

    async def open_working_set(self, w: WorkingSetOpen) -> WorkingSet:
        return WorkingSet.model_validate(await self._req("POST", "/working-sets", w))

    async def add_to_working_set(self, task_id: str, item: WorkingSetAdd) -> WorkingSet:
        return WorkingSet.model_validate(
            await self._req("POST", f"/working-sets/{task_id}/items", item)
        )

    async def get_working_set(self, task_id: str) -> WorkingSet:
        return WorkingSet.model_validate(await self._req("GET", f"/working-sets/{task_id}"))

    async def close_working_set(self, task_id: str) -> None:
        await self._req("DELETE", f"/working-sets/{task_id}")

    async def signal(self, s: FeedbackSignalIn) -> SignalRef:
        return SignalRef.model_validate(await self._req("POST", "/signals", s))


@pytest.fixture
async def archive(test_settings) -> AsyncIterator[Archive]:
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))
    yield a
    await a.close()


@pytest.fixture
async def client(test_settings, archive) -> AsyncIterator[httpx.AsyncClient]:
    settings = test_settings.model_copy(update={"service_tokens": TOKEN})
    app = create_app(settings, archive=archive, workers=0)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://archive.test",
            headers={"Authorization": f"Bearer {TOKEN}"},
        ) as c:  # fmt: skip
            yield c


@pytest.fixture(params=["library", "http"])
async def surface(request, archive, client):
    pid = f"contract-{secrets.token_hex(3)}"
    tenant = await archive.for_person(pid)
    if request.param == "library":
        return tenant, tenant
    return HttpBrain(client, pid, tenant), tenant
