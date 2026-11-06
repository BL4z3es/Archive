"""`Archive` and `TenantArchive`: the library facade (context/API.md §1).

The facade holds no logic. Every `TenantArchive` method lazily imports the
module that implements it and calls `<module>.<function>(tenant, ...)`. While
the implementing task has not landed, the call raises
`NotImplementedError("T-XXX")` naming it, so later tasks never edit this file.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from uuid import UUID

from archive.config import Settings, get_settings
from archive.contracts import (
    CommitAccepted,
    CommitStatus,
    ConsolidateRequest,
    ConsolidationReport,
    ContextPack,
    Embedder,
    EntityView,
    EpisodeIn,
    EpisodeRef,
    Extractor,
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
    TokenCounter,
    VerifiedOutcome,
    WorkingSet,
    WorkingSetAdd,
    WorkingSetOpen,
)

if TYPE_CHECKING:
    from datetime import datetime

    from psycopg_pool import AsyncConnectionPool

# facade method -> (module, function, implementing task)
IMPLEMENTATIONS: dict[str, tuple[str, str, str]] = {
    "log_episode": ("archive.episodes.service", "log_episode", "T-009"),
    "commit": ("archive.commit.service", "commit", "T-011"),
    "commit_status": ("archive.commit.service", "status", "T-011"),
    "job_status": ("archive.commit.service", "job_status", "T-011"),
    "recall": ("archive.recall.service", "recall", "T-012"),
    "open_working_set": ("archive.stm.service", "open", "T-013"),
    "add_to_working_set": ("archive.stm.service", "add", "T-013"),
    "get_working_set": ("archive.stm.service", "get", "T-013"),
    "close_working_set": ("archive.stm.service", "close", "T-013"),
    "rehydrate": ("archive.rehydrate.service", "rehydrate", "T-014"),
    "signal": ("archive.signals.service", "signal", "T-015"),
    "consolidate": ("archive.consolidate.service", "consolidate", "T-018"),
    "latest_consolidation": ("archive.consolidate.service", "latest", "T-018"),
    "forget": ("archive.forget.service", "forget", "T-019"),
    "entity": ("archive.graph.traverse", "entity", "T-012"),
    "neighbors": ("archive.graph.traverse", "tenant_neighbors", "T-012"),
    "export_subgraph": ("archive.graph.export", "tenant_export", "T-019"),
}


def _module_missing(exc: ModuleNotFoundError, module: str) -> bool:
    """True if `module` itself (or a parent package) is absent, not one of its imports."""
    return bool(exc.name) and (module == exc.name or module.startswith(f"{exc.name}."))


def load(module: str, name: str, task: str) -> Callable[..., Any]:
    """Import `module.name`, or raise NotImplementedError(task) if it does not exist yet."""
    try:
        mod = importlib.import_module(module)
    except ModuleNotFoundError as exc:
        if _module_missing(exc, module):
            raise NotImplementedError(task) from None
        raise
    obj = getattr(mod, name, None)
    if obj is None:
        raise NotImplementedError(task)
    return obj


def implementation(method: str) -> Callable[..., Any]:
    module, name, task = IMPLEMENTATIONS[method]
    return load(module, name, task)


def _optional(module: str, name: str, *args: Any) -> Any:
    """`module.name(*args)` if it exists yet, else None."""
    try:
        factory = load(module, name, "")
    except NotImplementedError:
        return None
    return factory(*args)


@dataclass
class TenantArchive:
    """One person's brain. Every object here is bound to that person's database only."""

    person_id: str
    pool: AsyncConnectionPool
    settings: Settings
    embedder: Embedder | None = None
    extractor: Extractor | None = None
    counter: TokenCounter | None = None
    extras: dict[str, Any] = field(default_factory=dict, repr=False)

    async def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        return await implementation(method)(self, *args, **kwargs)

    async def log_episode(self, episode: EpisodeIn) -> EpisodeRef:
        return await self._call("log_episode", episode)

    async def commit(self, outcome: VerifiedOutcome) -> CommitAccepted:
        return await self._call("commit", outcome)

    async def commit_status(self, job_id: UUID) -> CommitStatus:
        return await self._call("commit_status", job_id)

    async def job_status(self, job_id: UUID) -> JobStatus:
        return await self._call("job_status", job_id)

    async def recall(self, query: RecallQuery) -> RecallResult:
        return await self._call("recall", query)

    async def open_working_set(self, request: WorkingSetOpen) -> WorkingSet:
        return await self._call("open_working_set", request)

    async def add_to_working_set(self, task_id: str, item: WorkingSetAdd) -> WorkingSet:
        return await self._call("add_to_working_set", task_id, item)

    async def get_working_set(self, task_id: str) -> WorkingSet:
        return await self._call("get_working_set", task_id)

    async def close_working_set(self, task_id: str) -> None:
        return await self._call("close_working_set", task_id)

    async def rehydrate(
        self, request: RehydrateRequest, counter: TokenCounter | None = None
    ) -> ContextPack:
        return await self._call("rehydrate", request, counter)

    async def signal(self, signal: FeedbackSignalIn) -> SignalRef:
        return await self._call("signal", signal)

    async def consolidate(self, request: ConsolidateRequest) -> JobRef:
        return await self._call("consolidate", request)

    async def latest_consolidation(self) -> ConsolidationReport | None:
        return await self._call("latest_consolidation")

    async def forget(self, request: ForgetRequest) -> JobRef:
        return await self._call("forget", request)

    async def entity(self, name_or_id: str | UUID) -> EntityView | None:
        return await self._call("entity", name_or_id)

    async def neighbors(
        self, entity_id: UUID, depth: int = 1, as_of: datetime | None = None
    ) -> GraphView:
        return await self._call("neighbors", entity_id, depth, as_of)

    async def export_subgraph(self, entity_ids: list[UUID], depth: int) -> GraphBundle:
        return await self._call("export_subgraph", entity_ids, depth)


class Archive:
    """Entry point: `archive = await Archive.connect(settings)`, then `for_person`."""

    def __init__(
        self,
        settings: Settings,
        router: Any,
        embedder: Embedder | None = None,
        extractor: Extractor | None = None,
        counter: TokenCounter | None = None,
    ) -> None:
        self.settings = settings
        self.router = router
        self.embedder = embedder
        self.extractor = extractor
        self.counter = counter

    @classmethod
    async def connect(
        cls,
        settings: Settings | None = None,
        *,
        embedder: Embedder | None = None,
        extractor: Extractor | None = None,
        counter: TokenCounter | None = None,
    ) -> Archive:
        """Open the control database, the tenant router, the embedder and extractor.

        `embedder`, `extractor` and `counter` override what the settings select
        (tests pass fakes). One not given and not implemented yet stays None.
        """
        settings = settings or get_settings()
        router_cls = load("archive.tenancy.router", "TenantRouter", "T-005")
        router = router_cls(settings)
        await router.open()
        embedder = embedder or _optional("archive.embed", "load", settings)
        extractor = extractor or _optional("archive.extract", "load", settings)
        counter = counter or _optional("archive.tokens", "CharEstimateCounter")
        return cls(settings, router, embedder, extractor, counter)

    async def for_person(self, person_id: str) -> TenantArchive:
        """The person's TenantArchive; provisions their database on first use."""
        pool = await self.router.pool(person_id)
        return TenantArchive(
            person_id=person_id,
            pool=pool,
            settings=self.settings,
            embedder=self.embedder,
            extractor=self.extractor,
            counter=self.counter,
        )

    async def close(self) -> None:
        await self.router.close()

    async def __aenter__(self) -> Archive:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()
