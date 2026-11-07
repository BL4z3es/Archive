"""Extractor adapters: OpenAI-compatible HTTP adapter and FakeExtractor.

Owner: T-010. Public surface:
- `load(settings) -> Extractor`: the factory the facade uses (empty
  `extractor_base_url` selects `FakeExtractor`).
- `ExtractionFailed(ArchiveError)`: transport/timeout/HTTP failure after
  retries; messages carry no memory content and no API key.

The implementations live in sibling modules and are imported where used:
`archive.extract.fake.FakeExtractor` and
`archive.extract.openai_compat.OpenAICompatExtractor`. `load` picks between
them; tests import them directly.
"""

from __future__ import annotations

from archive.config import Settings
from archive.contracts import Extractor

from .errors import ExtractionFailed


def load(settings: Settings) -> Extractor:
    """Build the extractor `settings` select.

    Empty `extractor_base_url` (the default) gives the deterministic
    `FakeExtractor`; anything else gives `OpenAICompatExtractor`, with the
    API key optional (local servers need no Authorization header).
    """
    if not settings.extractor_base_url:
        from .fake import FakeExtractor

        return FakeExtractor()

    from .openai_compat import OpenAICompatExtractor

    return OpenAICompatExtractor(
        base_url=settings.extractor_base_url,
        model=settings.extractor_model,
        api_key=settings.extractor_api_key.get_secret_value()
        if settings.extractor_api_key
        else None,
        timeout=settings.extractor_timeout,
    )


__all__ = ["ExtractionFailed", "Extractor", "load"]
