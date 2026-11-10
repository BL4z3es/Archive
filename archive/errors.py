"""Archive's exception hierarchy (context/API.md, Errors). Frozen after T-002 (R1).

Each exception carries the HTTP status the service maps it to, and a stable
`code` for clients. Messages must never contain memory content (they reach
logs and HTTP error bodies).
"""

from __future__ import annotations


class ArchiveError(Exception):
    http_status: int = 500
    code: str = "archive_error"

    def __init__(self, message: str = "") -> None:
        super().__init__(message or self.code)
        self.message = message or self.code


class TenantNotFound(ArchiveError):
    """Person not provisioned and auto-provision disabled."""

    http_status = 404
    code = "tenant_not_found"


class TenantUnavailable(ArchiveError):
    """Tenant status is not `active`."""

    http_status = 503
    code = "tenant_unavailable"


class ValidationFailed(ArchiveError):
    """Contract violation."""

    http_status = 422
    code = "validation_failed"


class NotConfirmed(ArchiveError):
    """`forget` without `confirmed=True`."""

    http_status = 409
    code = "not_confirmed"


class WorkingSetNotFound(ArchiveError):
    """Unknown, closed or expired task."""

    http_status = 404
    code = "working_set_not_found"


class BudgetExceeded(ArchiveError):
    """Pinned items alone exceed the token budget."""

    http_status = 413
    code = "budget_exceeded"


class JobNotFound(ArchiveError):
    """Unknown job id, or not a commit job where a commit job is required."""

    http_status = 404
    code = "job_not_found"


class EmbedderMismatch(ArchiveError):
    """Query and document vectors come from different embedders."""

    http_status = 500
    code = "embedder_mismatch"


ERRORS_BY_CODE: dict[str, type[ArchiveError]] = {
    cls.code: cls
    for cls in (
        ArchiveError,
        TenantNotFound,
        TenantUnavailable,
        ValidationFailed,
        NotConfirmed,
        WorkingSetNotFound,
        BudgetExceeded,
        JobNotFound,
        EmbedderMismatch,
    )
}

__all__ = [
    "ERRORS_BY_CODE",
    "ArchiveError",
    "BudgetExceeded",
    "EmbedderMismatch",
    "JobNotFound",
    "NotConfirmed",
    "TenantNotFound",
    "TenantUnavailable",
    "ValidationFailed",
    "WorkingSetNotFound",
]
