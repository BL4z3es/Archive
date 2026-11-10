"""`ArchiveClient`: a typed async HTTP client with the library's method names.

The orchestrator calls Archive over HTTP through this SDK (ADR-0008):

    async with ArchiveClient("http://127.0.0.1:8795", token) as client:
        brain = client.for_person("person_123")
        await brain.log_episode(EpisodeIn(...))

Error mapping (mirrors archive.api.app's error bodies):

- known `error` code -> that class in archive.errors (message from the body);
- `not_implemented` (501) -> NotImplementedError naming the task;
- `unauthorized` (401) -> Unauthorized (defined here, mirroring the server's);
- `not_found` (404) -> None for entity() and latest_consolidation();
- `job_not_found` (404) -> archive.errors.JobNotFound, the library's own class;
- anything else -> ArchiveError.

Retries (never for non-idempotent calls): every GET and `commit` (idempotent on
outcome_id) retry connection errors, timeouts and 502/503/504, up to 3 attempts
with exponential backoff from `retry_backoff` seconds. `open_working_set` and
`close_working_set` are never retried (a retried DELETE of a closed set would
turn a 404 into a surprise); every other POST is not idempotent and is never
retried. A retried `commit` whose first attempt landed answers `duplicate=True`
for the caller's own first commit; harmless, the outcome is idempotent.

What differs from the library (HTTP limits, by design):

- connection errors and timeouts reach the caller as `httpx.TransportError`
  after the last retry, not as an archive.errors type;
- `Unauthorized` is defined here (so the SDK does not import FastAPI); it is
  not the server-side class, so catch this one. `JobNotFound` is the library's
  archive.errors class;
- `job_status` answers `CommitStatus` for a commit job (API.md), `JobStatus`
  for any other kind;
- a plain `http://` base URL is refused unless the host is loopback (127.0.0.0/8,
  `::1`, `localhost`) or a Tailscale `.ts.net` name (H-28: the bearer token would
  travel unencrypted); `https://` is always allowed, and so is any URL when a custom
  `transport` is passed (the transport decides where traffic goes). Violations raise
  `ValueError` at construction;
- constructing a client sets the `httpx` and `httpcore` loggers to WARNING (H-32:
  their INFO lines carry request URLs, hence person ids and entity names); no other
  logging configuration is touched;
- entity names and task ids containing `/`, or equal to `.` or `..`, cannot
  reach their routes (the server decodes `%2F` before matching; httpx removes
  dot segments), so those calls fail with a 404 or a validation error.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
from datetime import datetime
from typing import Any, TypeVar
from urllib.parse import quote, urlsplit
from uuid import UUID

import httpx
from pydantic import BaseModel

from archive.contracts import (
    CommitAccepted,
    CommitStatus,
    ConsolidateRequest,
    ConsolidationReport,
    ContextPack,
    EntityView,
    EpisodeIn,
    EpisodeRef,
    FeedbackSignalIn,
    ForgetRequest,
    GraphBundle,
    GraphView,
    JobRef,
    JobStatus,
    RecallQuery,
    RecallResult,
    RehydrateRequest,
    SignalRef,
    VerifiedOutcome,
    WorkingSet,
    WorkingSetAdd,
    WorkingSetOpen,
)
from archive.errors import ERRORS_BY_CODE, ArchiveError, JobNotFound

T = TypeVar("T")

RETRYABLE_STATUS = frozenset({502, 503, 504})


def _seg(value: Any) -> str:
    """Path segment for a task id, entity name or uuid (httpx decodes %2F in raw paths)."""
    return quote(str(value), safe="")


class Unauthorized(ArchiveError):
    """401: missing or invalid bearer token (mirrors archive.api.app.Unauthorized)."""

    http_status = 401
    code = "unauthorized"


_EXTRA_BY_CODE: dict[str, type[ArchiveError]] = {
    "unauthorized": Unauthorized,
}


def _raise_for_status(response: httpx.Response) -> None:
    """Map an HTTP error body to the matching archive.errors exception."""
    if response.status_code < 400:
        return
    try:
        body = response.json()
    except ValueError:
        body = {}
    code = body.get("error") if isinstance(body, dict) else None
    message = body.get("message", "") if isinstance(body, dict) else ""
    if response.status_code == 501 or code == "not_implemented":
        task = body.get("task") if isinstance(body, dict) else None
        raise NotImplementedError(str(task) if task else (message or "not implemented"))
    cls = _EXTRA_BY_CODE.get(code or "") or ERRORS_BY_CODE.get(code or "") or ArchiveError
    exc = cls(message or code or f"HTTP {response.status_code}")
    if code and cls is ArchiveError:
        exc.code = code  # instance attr: callers (entity, latest_consolidation) see the wire code
    raise exc


class RemoteTenant:
    """One person's brain over HTTP; the client half of TenantArchive."""

    def __init__(self, client: ArchiveClient, person_id: str) -> None:
        self._client = client
        self.person_id = person_id

    @property
    def _base(self) -> str:
        return f"/v1/persons/{_seg(self.person_id)}"

    async def _request(
        self,
        method: str,
        path: str,
        *,
        body: BaseModel | None = None,
        params: dict[str, Any] | None = None,
        retry: bool = False,
    ) -> Any:
        payload = body.model_dump(mode="json") if body is not None else None
        attempts = 3 if retry else 1
        for attempt in range(attempts):
            try:
                response = await self._client._http.request(
                    method, self._base + path, json=payload, params=params
                )
            except httpx.TransportError:  # connection errors, timeouts, reset reads
                if attempt + 1 >= attempts:
                    raise
                await asyncio.sleep(self._client.retry_backoff * 2**attempt)
                continue
            if retry and response.status_code in RETRYABLE_STATUS and attempt + 1 < attempts:
                await asyncio.sleep(self._client.retry_backoff * 2**attempt)
                continue
            _raise_for_status(response)
            return response.json() if response.content else None
        raise ArchiveError("unreachable")  # pragma: no cover

    async def _get(self, path: str, model: type[T], params: dict[str, Any] | None = None) -> T:
        return model.model_validate(await self._request("GET", path, params=params, retry=True))

    async def _post(self, path: str, body: BaseModel, model: type[T], *, retry: bool = False) -> T:
        return model.model_validate(await self._request("POST", path, body=body, retry=retry))

    async def log_episode(self, episode: EpisodeIn) -> EpisodeRef:
        return await self._post("/episodes", episode, EpisodeRef)

    async def commit(self, outcome: VerifiedOutcome) -> CommitAccepted:
        return await self._post("/outcomes", outcome, CommitAccepted, retry=True)

    async def commit_status(self, job_id: UUID) -> CommitStatus:
        """As the library: a job of another kind raises JobNotFound("not a commit job")."""
        data = await self._request("GET", f"/jobs/{_seg(job_id)}", retry=True)
        if data.get("kind", "commit") != "commit":  # API.md: other kinds answer JobStatus
            raise JobNotFound("not a commit job")
        return CommitStatus.model_validate(data)

    async def job_status(self, job_id: UUID) -> JobStatus | CommitStatus:
        """API.md: `GET /jobs/{id}` answers `CommitStatus` for a commit job, else `JobStatus`.

        Over HTTP a commit job therefore comes back as `CommitStatus` (it has no
        `kind` or `attempts`); every other kind as `JobStatus`, as in the library.
        """
        data = await self._request("GET", f"/jobs/{_seg(job_id)}", retry=True)
        model = JobStatus if "kind" in data else CommitStatus
        return model.model_validate(data)

    async def recall(self, query: RecallQuery) -> RecallResult:
        return await self._post("/recall", query, RecallResult)

    async def open_working_set(self, request: WorkingSetOpen) -> WorkingSet:
        return await self._post("/working-sets", request, WorkingSet)

    async def add_to_working_set(self, task_id: str, item: WorkingSetAdd) -> WorkingSet:
        return await self._post(f"/working-sets/{_seg(task_id)}/items", item, WorkingSet)

    async def get_working_set(self, task_id: str) -> WorkingSet:
        return await self._get(f"/working-sets/{_seg(task_id)}", WorkingSet)

    async def close_working_set(self, task_id: str) -> None:
        await self._request("DELETE", f"/working-sets/{_seg(task_id)}")

    async def rehydrate(self, request: RehydrateRequest) -> ContextPack:
        return await self._post("/rehydrate", request, ContextPack)

    async def signal(self, signal: FeedbackSignalIn) -> SignalRef:
        return await self._post("/signals", signal, SignalRef)

    async def consolidate(self, request: ConsolidateRequest) -> JobRef:
        return await self._post("/consolidate", request, JobRef)

    async def latest_consolidation(self) -> ConsolidationReport | None:
        try:
            return await self._get("/consolidation/latest", ConsolidationReport)
        except ArchiveError as exc:
            if exc.code == "not_found":
                return None
            raise

    async def forget(self, request: ForgetRequest) -> JobRef:
        return await self._post("/forget", request, JobRef)

    async def entity(self, name_or_id: str | UUID) -> EntityView | None:
        try:
            if isinstance(name_or_id, UUID):
                return await self._get(f"/entities/{_seg(name_or_id)}", EntityView)
            try:  # an id as text still takes the id route; anything else is a name (query form)
                return await self._get(f"/entities/{_seg(UUID(name_or_id))}", EntityView)
            except ValueError:
                return await self._get("/entities", EntityView, params={"name": name_or_id})
        except ArchiveError as exc:
            if exc.code == "not_found":
                return None
            raise

    async def neighbors(
        self, entity_id: UUID, depth: int = 1, as_of: datetime | None = None
    ) -> GraphView:
        params: dict[str, Any] = {"depth": depth}
        if as_of is not None:
            params["as_of"] = as_of.isoformat()
        return await self._get(f"/entities/{_seg(entity_id)}/neighbors", GraphView, params=params)

    async def export_subgraph(self, entity_ids: list[UUID], depth: int) -> GraphBundle:
        raise NotImplementedError("T-019")


def _host_is_trusted_for_http(host: str) -> bool:
    host = host.lower().rstrip(".")
    if host == "localhost" or host.endswith(".ts.net"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _check_base_url(base_url: str) -> None:
    """H-28: refuse plain http to a host that is neither loopback nor on the tailnet."""
    parts = urlsplit(base_url)
    if parts.scheme.lower() == "http" and not _host_is_trusted_for_http(parts.hostname or ""):
        raise ValueError(
            f"refusing plain http to {parts.hostname or base_url!r}: the bearer token would "
            "travel unencrypted. Use https, a loopback host, or a Tailscale .ts.net name."
        )


class ArchiveClient:
    """Owns one `httpx.AsyncClient`; use as an async context manager.

    `transport` lets tests pass `httpx.ASGITransport(app=...)` (or MockTransport);
    `timeout` is the per-request httpx timeout; `retry_backoff` is the base of the
    exponential backoff (0 in tests).
    """

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 30.0,
        retry_backoff: float = 0.2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if transport is None:
            _check_base_url(base_url)
        # H-32: httpx logs every request URL at INFO (person ids, entity names).
        for name in ("httpx", "httpcore"):
            logging.getLogger(name).setLevel(logging.WARNING)
        self.retry_backoff = retry_backoff
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout,
            transport=transport,
        )

    def for_person(self, person_id: str) -> RemoteTenant:
        """The person's remote TenantArchive (same method names as the library)."""
        return RemoteTenant(self, person_id)

    async def close(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> ArchiveClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()
