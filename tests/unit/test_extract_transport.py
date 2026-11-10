"""Extractor base-URL rule (H-15)."""

from __future__ import annotations

import pytest

from archive.extract.openai_compat import OpenAICompatExtractor


@pytest.mark.parametrize(
    "url",
    [
        "https://api.openai.com/v1",
        "http://127.0.0.1:8000/v1",
        "http://localhost:11434/v1",
        "http://[::1]:8000/v1",
    ],
)
def test_allowed(url):
    OpenAICompatExtractor(base_url=url, model="m")


@pytest.mark.parametrize(
    "url",
    [
        "http://llm.example.com/v1",
        "http://203.0.113.9/v1",
        "http://localhost.evil.com/v1",
        "http://host.ts.net/v1",
        "ftp://127.0.0.1/v1",
        "llm.example.com/v1",
    ],
)
def test_refused(url):
    with pytest.raises(ValueError, match="extractor base URL"):
        OpenAICompatExtractor(base_url=url, model="m")
