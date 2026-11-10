"""Transport privacy: client base-URL rule (H-28), httpx loggers (H-32), unit flags (H-7)."""

from __future__ import annotations

import logging
from pathlib import Path

import httpx
import pytest

from archive.client import ArchiveClient

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8795",
        "http://127.5.6.7:1",
        "http://localhost:8795",
        "http://[::1]:8795",
        "http://racknerd-vps.taila90cd3.ts.net",
        "https://archive.example.com",
        "https://203.0.113.9",
    ],
)
def test_allowed_urls(url):
    ArchiveClient(url, "tok")


@pytest.mark.parametrize(
    "url",
    [
        "http://archive.example.com",
        "http://203.0.113.9:8795",
        "http://evil-ts.net",
        "http://localhost.evil.com",
        "http://ts.net.evil.com",
    ],
)
def test_refused_urls(url):
    with pytest.raises(ValueError, match="plain http"):
        ArchiveClient(url, "tok")


def test_custom_transport_allows_any_url():
    handler = httpx.MockTransport(lambda request: httpx.Response(200))
    ArchiveClient("http://archive.test", "tok", transport=handler)


def test_httpx_loggers_set_to_warning():
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.INFO)
    ArchiveClient("http://127.0.0.1:1", "tok")
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING


def test_unit_disables_access_log_and_keeps_production_guard():
    text = (ROOT / "deploy" / "archive.service").read_text()
    exec_start = next(line for line in text.splitlines() if line.startswith("ExecStart="))
    assert "--no-access-log" in exec_start
    assert exec_start.startswith("ExecStart=/usr/bin/env ARCHIVE_ENV=production ")
