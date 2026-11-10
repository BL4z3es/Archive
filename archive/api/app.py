"""HTTP service (API.md §2): a thin mapping of the library, loopback only.

    env/bin/python -m uvicorn archive.api.app:create_app --factory --host 127.0.0.1 --port 8795

- Every route but `/v1/health` needs `Authorization: Bearer <token>` with a
  token from `ARCHIVE_SERVICE_TOKENS` (constant-time compare; no tokens
  configured = every request refused).
- Errors: `{"error": <code>, "message": ...}` with the status from
  archive.errors; a method whose task has not landed answers 501 naming it.
  Error bodies never echo request input (it may be memory content).
- Limits and switches are runtime policy (archive.policy, ADR-0011): oversized input and
  forbidden task ids answer 422 `validation_failed`; with `tenancy.reads_provision` off, a
  read for a person without a database answers 404 `tenant_not_found` and creates nothing.
  `GET /v1/admin/policy` and `PUT /v1/admin/policy/{key}` read and change the policy.
- With `ARCHIVE_WORKERS > 0` the app also runs that many job workers
  in-process (archive.worker); they stop gracefully on shutdown.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import subprocess
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, ValidationError

from archive import policy
from archive.config import Settings, get_settings
from archive.contracts import (
    CommitAccepted,
    ConsolidateRequest,
    ContextPack,
    EpisodeIn,
    EpisodeRef,
    FeedbackSignalIn,
    ForgetRequest,
    JobRef,
    RecallQuery,
    RecallResult,
    RehydrateRequest,
    SignalRef,
    VerifiedOutcome,
    WorkingSet,
    WorkingSetAdd,
    WorkingSetOpen,
)
from archive.core import Archive, TenantArchive
from archive.errors import ArchiveError, TenantNotFound, ValidationFailed
from archive.policy import enforce

log = logging.getLogger("archive.api")
ROOT = Path(__file__).resolve().parents[2]


def deployed_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
            check=True, timeout=5,
        ).stdout.strip()  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _error(status: int, code: str, message: str, **extra: Any) -> JSONResponse:
    return JSONResponse({"error": code, "message": message, **extra}, status_code=status)


def _validation_body(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"loc": [str(p) for p in e.get("loc", ())], "msg": e.get("msg", "")} for e in errors]


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ArchiveError)
    async def archive_error(_: Request, exc: ArchiveError) -> JSONResponse:
        return _error(exc.http_status, exc.code, exc.message)

    @app.exception_handler(NotImplementedError)
    async def not_built(_: Request, exc: NotImplementedError) -> JSONResponse:
        task = str(exc) or "unknown"
        return _error(501, "not_implemented", f"implemented by {task}", task=task)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _error(422, "validation_failed", "request does not match the contract",
                      detail=_validation_body(exc.errors()))  # fmt: skip

    @app.exception_handler(ValidationError)
    async def bad_model(_: Request, exc: ValidationError) -> JSONResponse:
        detail = _validation_body(exc.errors(include_input=False, include_url=False))
        return _error(422, "validation_failed", "value does not match the contract", detail=detail)


def require_token(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    tokens: list[str] = request.app.state.settings.tokens
    presented = ""
    if authorization and authorization.lower().startswith("bearer "):
        presented = authorization[7:].strip()
    ok = False
    for token in tokens:  # compare against all, constant time each
        ok |= hmac.compare_digest(presented.encode(), token.encode())
    if not (ok and presented):
        raise Unauthorized("missing or invalid bearer token")


class Unauthorized(ArchiveError):
    http_status = 401
    code = "unauthorized"


def brain(request: Request, pid: str) -> Callable[[], Awaitable[TenantArchive]]:
    """The person's TenantArchive, resolved lazily: only after the body validated,
    so a malformed request never provisions a database."""

    async def resolve() -> TenantArchive:
        return await request.app.state.archive.for_person(pid)

    return resolve


def reader(request: Request, pid: str) -> Callable[[], Awaitable[TenantArchive]]:
    """Like `brain`, for reads: with `tenancy.reads_provision` off, a person without a
    database is 404 `tenant_not_found` and nothing is created."""

    async def resolve() -> TenantArchive:
        app = request.app
        if not await policy.get("tenancy.reads_provision", settings=app.state.settings):
            tenant = await app.state.archive.router.tenant(pid)
            if tenant is None or tenant.status == "provisioning":
                raise TenantNotFound("no memory exists for this person")
        return await app.state.archive.for_person(pid)

    return resolve


Brain = Annotated[Callable[[], Awaitable[TenantArchive]], Depends(brain)]
ReadBrain = Annotated[Callable[[], Awaitable[TenantArchive]], Depends(reader)]


class PolicyChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: Any
    reason: str


def _settings(request: Request) -> Settings:
    return request.app.state.settings  # type: ignore[no-any-return]


def build_router() -> APIRouter:
    r = APIRouter(prefix="/v1/persons/{pid}", dependencies=[Depends(require_token)])

    @r.post("/episodes", status_code=201, response_model=EpisodeRef)
    async def log_episode(body: EpisodeIn, tenant: Brain, request: Request) -> Any:
        cfg = _settings(request)
        await enforce.check_chars("limits.episode_content_chars", body.content, "content", cfg)
        await enforce.check_task_id(body.task_id, cfg)
        t = await tenant()
        return await t.log_episode(body)

    @r.post("/outcomes", status_code=202, response_model=CommitAccepted)
    async def commit(body: VerifiedOutcome, tenant: Brain, request: Request) -> Any:
        cfg = _settings(request)
        await enforce.check_chars("limits.outcome_summary_chars", body.summary, "summary", cfg)
        await enforce.check_task_id(body.task_id, cfg)
        t = await tenant()
        return await t.commit(body)

    @r.get("/jobs/{job_id}")
    async def job(job_id: UUID, tenant: ReadBrain) -> Any:
        t = await tenant()
        status = await t.job_status(job_id)
        if status.kind == "commit":
            return (await t.commit_status(job_id)).model_dump(mode="json")
        return status.model_dump(mode="json")

    @r.post("/recall", response_model=RecallResult)
    async def recall(body: RecallQuery, tenant: ReadBrain, request: Request) -> Any:
        cfg = _settings(request)
        await enforce.check_chars("limits.recall_text_chars", body.text, "text", cfg)
        await enforce.check_words("limits.recall_words", body.text, "text", cfg)
        await enforce.check_at_most(
            "limits.token_budget_max", body.token_budget, "token_budget", cfg
        )
        await enforce.check_task_id(body.task_id, cfg)
        t = await tenant()
        return await t.recall(body)

    @r.post("/working-sets", status_code=201, response_model=WorkingSet)
    async def open_ws(body: WorkingSetOpen, tenant: Brain, request: Request) -> Any:
        cfg = _settings(request)
        await enforce.check_task_id(body.task_id, cfg)
        await enforce.check_task_id(body.parent_task_id, cfg)
        await enforce.check_at_most(
            "limits.token_budget_max", body.token_budget, "token_budget", cfg
        )
        await enforce.check_at_most("limits.ttl_seconds_max", body.ttl_seconds, "ttl_seconds", cfg)
        t = await tenant()
        return await t.open_working_set(body)

    @r.get("/working-sets/{task_id}", response_model=WorkingSet)
    async def get_ws(task_id: str, tenant: ReadBrain, request: Request) -> Any:
        await enforce.check_task_id(task_id, _settings(request))
        t = await tenant()
        return await t.get_working_set(task_id)

    @r.post("/working-sets/{task_id}/items", response_model=WorkingSet)
    async def add_ws(task_id: str, body: WorkingSetAdd, tenant: ReadBrain, request: Request) -> Any:
        await enforce.check_task_id(task_id, _settings(request))
        t = await tenant()  # an existing working set is needed: never creates a database
        return await t.add_to_working_set(task_id, body)

    @r.delete("/working-sets/{task_id}", status_code=204)
    async def close_ws(task_id: str, tenant: ReadBrain, request: Request) -> Response:
        await enforce.check_task_id(task_id, _settings(request))
        t = await tenant()
        await t.close_working_set(task_id)
        return Response(status_code=204)

    @r.post("/rehydrate", response_model=ContextPack)
    async def rehydrate(body: RehydrateRequest, tenant: ReadBrain, request: Request) -> Any:
        cfg = _settings(request)
        await enforce.check_task_id(body.task_id, cfg)
        await enforce.check_at_most(
            "limits.token_budget_max", body.token_budget, "token_budget", cfg
        )
        t = await tenant()
        return await t.rehydrate(body)

    @r.post("/signals", status_code=201, response_model=SignalRef)
    async def signal(body: FeedbackSignalIn, tenant: Brain, request: Request) -> Any:
        await enforce.check_task_id(body.task_id, _settings(request))
        t = await tenant()
        return await t.signal(body)

    @r.post("/consolidate", status_code=202, response_model=JobRef)
    async def consolidate(body: ConsolidateRequest, tenant: Brain) -> Any:
        t = await tenant()
        return await t.consolidate(body)

    @r.get("/consolidation/latest")
    async def latest(tenant: ReadBrain) -> Any:
        t = await tenant()
        report = await t.latest_consolidation()
        if report is None:
            return _error(404, "not_found", "no consolidation run yet")
        return report.model_dump(mode="json")

    @r.post("/forget", status_code=202, response_model=JobRef)
    async def forget(body: ForgetRequest, tenant: Brain) -> Any:
        t = await tenant()
        return await t.forget(body)

    @r.get("/entities")
    async def entity_by_name(name: str, tenant: ReadBrain) -> Any:
        t = await tenant()
        view = await t.entity(name)
        if view is None:
            return _error(404, "not_found", "no such entity")
        return view.model_dump(mode="json")

    @r.get("/entities/{entity_id}")
    async def entity(entity_id: str, tenant: ReadBrain) -> Any:
        try:
            eid = UUID(entity_id)
        except ValueError:
            raise ValidationFailed(
                "this route takes an entity id; look an entity up by name with "
                "GET /v1/persons/{pid}/entities?name=..."
            ) from None
        t = await tenant()
        view = await t.entity(eid)
        if view is None:
            return _error(404, "not_found", "no such entity")
        return view.model_dump(mode="json")

    @r.get("/entities/{entity_id}/neighbors")
    async def neighbors(
        entity_id: UUID, tenant: ReadBrain, depth: int = 1, as_of: datetime | None = None,
    ) -> Any:  # fmt: skip
        if not 0 <= depth <= 2:
            return _error(422, "validation_failed", "depth must be 0, 1 or 2")
        t = await tenant()
        return (await t.neighbors(entity_id, depth, as_of)).model_dump(mode="json")

    return r


def build_admin_router() -> APIRouter:
    a = APIRouter(prefix="/v1/admin", dependencies=[Depends(require_token)])

    @a.get("/policy")
    async def policy_list(request: Request) -> Any:
        entries = await policy.list_all(settings=_settings(request))
        return {"policy": [vars(e) for e in entries]}

    @a.put("/policy/{key}")
    async def policy_set(key: str, body: PolicyChange, request: Request) -> Any:
        old, new, changed = await policy.set_value(
            key, body.value, changed_by="api", reason=body.reason, settings=_settings(request)
        )
        return {"key": key, "old": old, "new": new, "changed": changed}

    return a


def create_app(
    settings: Settings | None = None,
    *,
    archive: Archive | None = None,
    workers: int | None = None,
) -> FastAPI:
    """The FastAPI app. `uvicorn --factory` calls it with no arguments (settings from env)."""
    settings = settings or get_settings()
    n_workers = settings.workers if workers is None else workers

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        from archive.worker import Worker

        owned = archive is None
        policy.bind(settings)  # the scrubber and the forget job read the same control database
        app.state.archive = archive or await Archive.connect(settings)
        app.state.commit = deployed_commit()
        runners = [Worker(app.state.archive) for _ in range(n_workers)]
        tasks = [asyncio.create_task(w.run_forever()) for w in runners]
        try:
            yield
        finally:
            for w in runners:
                w.stop()
            if tasks:
                done, pending = await asyncio.wait(tasks, timeout=settings.job_lease_seconds / 4)
                for task in pending:
                    task.cancel()  # releases the job it holds (archive.worker)
                await asyncio.gather(*pending, return_exceptions=True)
            if owned:
                await app.state.archive.close()

    app = FastAPI(
        title="Archive", version="1", lifespan=lifespan, docs_url=None, redoc_url=None,
        openapi_url=None,
    )  # fmt: skip
    app.state.settings = settings
    install_error_handlers(app)

    @app.middleware("http")
    async def auth_first(request: Request, call_next: Any) -> Any:
        """Authenticate /v1/persons/* before the body is parsed (401 beats 422)."""
        if request.url.path.startswith(("/v1/persons/", "/v1/admin/")):
            try:
                require_token(request, request.headers.get("authorization"))
            except Unauthorized as exc:
                return _error(exc.http_status, exc.code, exc.message)
        return await call_next(request)

    @app.middleware("http")
    async def request_log(request: Request, call_next: Any) -> Any:
        """One line per request: method, route template, status, time (T-029 follow-up).

        The template (`/v1/persons/{person_id}/recall`), never the path, so person
        ids, entity names and task ids stay out of the log.
        """
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            template = getattr(route, "path", None) or "<unmatched>"
            log.info("%s %s %d %.1fms", request.method, template, status,
                     (time.perf_counter() - started) * 1000)  # fmt: skip

    @app.get("/v1/health")
    async def health(request: Request) -> JSONResponse:
        state = request.app.state
        db = "ok"
        try:
            async with state.archive.router.control.connection() as conn:
                await conn.execute("SELECT 1")
        except Exception:
            db = "down"
        embedder = getattr(state.archive.embedder, "embedder_id", None)
        body = {"status": "ok" if db == "ok" else "degraded", "db": db,
                "embedder_id": embedder, "commit": state.commit}  # fmt: skip
        return JSONResponse(body, status_code=200 if db == "ok" else 503)

    app.include_router(build_router())
    app.include_router(build_admin_router())
    return app
