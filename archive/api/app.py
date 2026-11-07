"""HTTP service (API.md §2): a thin mapping of the library, loopback only.

    env/bin/python -m uvicorn archive.api.app:create_app --factory --host 127.0.0.1 --port 8795

- Every route but `/v1/health` needs `Authorization: Bearer <token>` with a
  token from `ARCHIVE_SERVICE_TOKENS` (constant-time compare; no tokens
  configured = every request refused).
- Errors: `{"error": <code>, "message": ...}` with the status from
  archive.errors; a method whose task has not landed answers 501 naming it.
  Error bodies never echo request input (it may be memory content).
- With `ARCHIVE_WORKERS > 0` the app also runs that many job workers
  in-process (archive.worker); they stop gracefully on shutdown.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import subprocess
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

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
from archive.errors import ArchiveError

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


Brain = Annotated[Callable[[], Awaitable[TenantArchive]], Depends(brain)]


def build_router() -> APIRouter:
    r = APIRouter(prefix="/v1/persons/{pid}", dependencies=[Depends(require_token)])

    @r.post("/episodes", status_code=201, response_model=EpisodeRef)
    async def log_episode(body: EpisodeIn, tenant: Brain) -> Any:
        t = await tenant()
        return await t.log_episode(body)

    @r.post("/outcomes", status_code=202, response_model=CommitAccepted)
    async def commit(body: VerifiedOutcome, tenant: Brain) -> Any:
        t = await tenant()
        return await t.commit(body)

    @r.get("/jobs/{job_id}")
    async def job(job_id: UUID, tenant: Brain) -> Any:
        t = await tenant()
        status = await t.job_status(job_id)
        if status.kind == "commit":
            return (await t.commit_status(job_id)).model_dump(mode="json")
        return status.model_dump(mode="json")

    @r.post("/recall", response_model=RecallResult)
    async def recall(body: RecallQuery, tenant: Brain) -> Any:
        t = await tenant()
        return await t.recall(body)

    @r.post("/working-sets", status_code=201, response_model=WorkingSet)
    async def open_ws(body: WorkingSetOpen, tenant: Brain) -> Any:
        t = await tenant()
        return await t.open_working_set(body)

    @r.get("/working-sets/{task_id}", response_model=WorkingSet)
    async def get_ws(task_id: str, tenant: Brain) -> Any:
        t = await tenant()
        return await t.get_working_set(task_id)

    @r.post("/working-sets/{task_id}/items", response_model=WorkingSet)
    async def add_ws(task_id: str, body: WorkingSetAdd, tenant: Brain) -> Any:
        t = await tenant()
        return await t.add_to_working_set(task_id, body)

    @r.delete("/working-sets/{task_id}", status_code=204)
    async def close_ws(task_id: str, tenant: Brain) -> Response:
        t = await tenant()
        await t.close_working_set(task_id)
        return Response(status_code=204)

    @r.post("/rehydrate", response_model=ContextPack)
    async def rehydrate(body: RehydrateRequest, tenant: Brain) -> Any:
        t = await tenant()
        return await t.rehydrate(body)

    @r.post("/signals", status_code=201, response_model=SignalRef)
    async def signal(body: FeedbackSignalIn, tenant: Brain) -> Any:
        t = await tenant()
        return await t.signal(body)

    @r.post("/consolidate", status_code=202, response_model=JobRef)
    async def consolidate(body: ConsolidateRequest, tenant: Brain) -> Any:
        t = await tenant()
        return await t.consolidate(body)

    @r.get("/consolidation/latest")
    async def latest(tenant: Brain) -> Any:
        t = await tenant()
        report = await t.latest_consolidation()
        if report is None:
            return _error(404, "not_found", "no consolidation run yet")
        return report.model_dump(mode="json")

    @r.post("/forget", status_code=202, response_model=JobRef)
    async def forget(body: ForgetRequest, tenant: Brain) -> Any:
        t = await tenant()
        return await t.forget(body)

    @r.get("/entities/{name_or_id}")
    async def entity(name_or_id: str, tenant: Brain) -> Any:
        t = await tenant()
        view = await t.entity(name_or_id)
        if view is None:
            return _error(404, "not_found", "no such entity")
        return view.model_dump(mode="json")

    @r.get("/entities/{entity_id}/neighbors")
    async def neighbors(
        entity_id: UUID, tenant: Brain, depth: int = 1, as_of: datetime | None = None,
    ) -> Any:  # fmt: skip
        if not 0 <= depth <= 2:
            return _error(422, "validation_failed", "depth must be 0, 1 or 2")
        t = await tenant()
        return (await t.neighbors(entity_id, depth, as_of)).model_dump(mode="json")

    return r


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
        if request.url.path.startswith("/v1/persons/"):
            try:
                require_token(request, request.headers.get("authorization"))
            except Unauthorized as exc:
                return _error(exc.http_status, exc.code, exc.message)
        return await call_next(request)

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
    return app
