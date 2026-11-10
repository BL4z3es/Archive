"""Relative dates through FakeExtractor and the LLM adapter (no network)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import httpx

from archive.extract.fake import FakeExtractor
from archive.extract.openai_compat import OpenAICompatExtractor

# Wednesday 2026-11-11 10:00 in Istanbul.
OCCURRED = datetime(2026, 11, 11, 7, 0, tzinfo=UTC)


async def extract(text, **kw):
    return await FakeExtractor().extract(text, [], [], occurred_at=OCCURRED, **kw)


def valid_from(result):
    return [ln.valid_from for ln in result.learnings]


def midnight_utc(y, m, d):
    """Midnight starting this day in Istanbul (UTC+3, no DST), as an aware datetime."""
    return datetime(y, m, d, tzinfo=ZoneInfo("Europe/Istanbul"))


async def test_english_trailing_and_leading_expressions():
    r = await extract("Ayla moved to Ankara yesterday.")
    assert valid_from(r) == [midnight_utc(2026, 11, 10)]
    r = await extract("Last month Ayla moved to Ankara.")
    assert valid_from(r) == [midnight_utc(2026, 10, 11)]
    r = await extract("Ayla works at Axiom since 3 days ago.")
    assert valid_from(r) == [midnight_utc(2026, 11, 8)]


async def test_turkish_expression_between_subject_and_object():
    r = await extract("Ayla dün Ankara'ya taşındı.")
    assert [(ln.object, ln.valid_from) for ln in r.learnings] == [
        ("Ankara", midnight_utc(2026, 11, 10))
    ]
    r = await extract("Demir geçen ay İzmir'de çalışıyor.")
    assert valid_from(r) == [midnight_utc(2026, 10, 11)]
    r = await extract("Ayla Bursa'ya taşındı, evvelsi gün.")
    assert valid_from(r) == [midnight_utc(2026, 11, 9)]


async def test_only_the_sentence_with_the_expression_is_dated():
    r = await extract("Ayla lives in Ankara. Demir moved to Izmir tomorrow.")
    by_subject = {ln.subject: ln.valid_from for ln in r.learnings}
    assert by_subject == {"Ayla": None, "Demir": midnight_utc(2026, 11, 12)}


async def test_value_is_aware_start_of_day_in_timezone():
    r = await extract("Ayla moved to Ankara today.")
    got = r.learnings[0].valid_from
    assert got.utcoffset().total_seconds() == 3 * 3600 and (got.hour, got.minute) == (0, 0)
    r = await extract("Ayla moved to Ankara today.", timezone="America/New_York")
    assert r.learnings[0].valid_from.utcoffset().total_seconds() == -5 * 3600


async def test_not_wall_clock_and_no_occurred_at_no_date():
    old = datetime(2020, 2, 29, 12, tzinfo=UTC)
    r = await FakeExtractor().extract("Ayla moved to Ankara yesterday.", [], [], occurred_at=old)
    assert r.learnings[0].valid_from.date().isoformat() == "2020-02-28"
    r = await FakeExtractor().extract("Ayla moved to Ankara yesterday.", [], [])
    assert r.learnings[0].valid_from is None


async def test_no_expression_leaves_valid_from_unset():
    r = await extract("Ayla lives in Ankara.")
    assert valid_from(r) == [None]


def llm(responder):
    ex = OpenAICompatExtractor(base_url="https://llm.test/v1", model="m", timeout=5.0)
    ex._client = httpx.AsyncClient(transport=httpx.MockTransport(responder))
    return ex


def reply(valid):
    body = {
        "entities": [],
        "learnings": [{"statement": "Ayla lives in Ankara", "valid_from": valid}],
    }
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(body)}}]})


async def test_llm_prompt_carries_occurred_at_and_timezone():
    seen = []

    def responder(request):
        seen.append(json.loads(request.content))
        return reply("2026-11-10")

    r = await llm(responder).extract("s", [], [], occurred_at=OCCURRED, timezone="Europe/Istanbul")
    system, user = (m["content"] for m in seen[0]["messages"])
    assert "Occurred at: 2026-11-11T10:00+03:00 (Wednesday, timezone Europe/Istanbul)" in user
    assert "Occurred at" in system and "never against today's date" in system
    got = r.learnings[0].valid_from
    assert got.tzinfo is not None and got == datetime(2026, 11, 9, 21, tzinfo=UTC)


async def test_llm_without_occurred_at_has_no_line():
    seen = []

    def responder(request):
        seen.append(json.loads(request.content))
        return reply(None)

    await llm(responder).extract("s", [], [])
    assert "Occurred at:" not in seen[0]["messages"][1]["content"]


async def test_llm_far_future_valid_from_is_dropped_and_logged(caplog):
    with caplog.at_level(logging.WARNING, logger="archive.extract.openai_compat"):
        r = await llm(lambda req: reply("2030-01-01")).extract("s", [], [], occurred_at=OCCURRED)
    assert r.learnings[0].valid_from is None
    assert "dropping valid_from" in caplog.text and "Ayla" not in caplog.text


async def test_llm_near_future_and_past_kept():
    r = await llm(lambda req: reply("2027-06-01")).extract("s", [], [], occurred_at=OCCURRED)
    assert r.learnings[0].valid_from is not None
    r = await llm(lambda req: reply("2019-01-01")).extract("s", [], [], occurred_at=OCCURRED)
    assert r.learnings[0].valid_from.year == 2019
