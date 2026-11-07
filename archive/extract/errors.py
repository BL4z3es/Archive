"""Extractor-specific errors. Owner: T-010.

`ExtractionFailed` is not in `archive.errors.ERRORS_BY_CODE`: the frozen
error table (R1) is for client-facing API errors, while extraction runs
inside a worker job. It subclasses `ArchiveError` so pipeline code can catch
the base class. Messages never contain memory content or the API key.
"""

from __future__ import annotations

from archive.errors import ArchiveError


class ExtractionFailed(ArchiveError):
    """The extraction endpoint could not be reached or answered unusably.

    Covers timeouts, transport errors, and non-retryable HTTP status codes
    (and a 5xx that still fails after its one retry).
    """

    http_status = 502
    code = "extraction_failed"


__all__ = ["ExtractionFailed"]
