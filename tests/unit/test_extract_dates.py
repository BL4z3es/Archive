"""Relative date resolver: both languages, boundaries, timezones, DST."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from archive.extract.dates import add_months, resolve_date, resolve_valid_from

IST = "Europe/Istanbul"
# Wednesday 2026-11-11 10:00 in Istanbul (07:00 UTC).
NOW = datetime(2026, 11, 11, 7, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ayla moved to Ankara yesterday", date(2026, 11, 10)),
        ("Ayla moved to Ankara today", date(2026, 11, 11)),
        ("Ayla moves to Ankara tomorrow", date(2026, 11, 12)),
        ("the day before yesterday", date(2026, 11, 9)),
        ("It happened last week", date(2026, 11, 4)),
        ("It happened last month", date(2026, 10, 11)),
        ("It happened 3 days ago", date(2026, 11, 8)),
        ("It happened 1 day ago", date(2026, 11, 10)),
        ("We meet next Monday", date(2026, 11, 16)),
        ("We meet next Wednesday", date(2026, 11, 18)),  # strictly after today
        ("We meet next Friday", date(2026, 11, 13)),
        ("Ayla dün taşındı", date(2026, 11, 10)),
        ("Dün Ankara'ya gittik", date(2026, 11, 10)),
        ("bugün", date(2026, 11, 11)),
        ("YARIN görüşürüz", date(2026, 11, 12)),
        ("yarın", date(2026, 11, 12)),
        ("evvelsi gün", date(2026, 11, 9)),
        ("geçen hafta", date(2026, 11, 4)),
        ("geçen ay", date(2026, 10, 11)),
        ("5 gün önce", date(2026, 11, 6)),
        ("gelecek pazartesi", date(2026, 11, 16)),
        ("önümüzdeki pazartesi", date(2026, 11, 16)),
        ("önümüzdeki salı", date(2026, 11, 17)),
        ("gelecek cumartesi", date(2026, 11, 14)),
        ("gelecek cuma", date(2026, 11, 13)),
        ("gelecek pazar", date(2026, 11, 15)),
    ],
)
def test_expressions(text, expected):
    assert resolve_date(text, NOW, IST) == expected


@pytest.mark.parametrize("text", ["", "no date here", "dünya güzel", "yesterdays", "next week"])
def test_no_expression(text):
    assert resolve_date(text, NOW, IST) is None


def test_first_expression_wins():
    assert resolve_date("tomorrow, not yesterday", NOW, IST) == date(2026, 11, 12)


def test_month_and_year_boundaries():
    new_year = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
    assert resolve_date("yesterday", new_year, IST) == date(2025, 12, 31)
    assert resolve_date("last month", new_year, IST) == date(2025, 12, 1)
    assert resolve_date("next Monday", new_year, IST) == date(2026, 1, 5)
    assert resolve_date("10 gün önce", new_year, IST) == date(2025, 12, 22)
    assert resolve_date("tomorrow", datetime(2024, 2, 28, 9, tzinfo=UTC), IST) == date(2024, 2, 29)
    assert resolve_date("tomorrow", datetime(2026, 12, 31, 9, tzinfo=UTC), IST) == date(2027, 1, 1)


def test_last_month_clamps_to_month_end():
    assert add_months(date(2026, 3, 31), -1) == date(2026, 2, 28)
    assert add_months(date(2024, 3, 31), -1) == date(2024, 2, 29)
    assert add_months(date(2026, 1, 15), -1) == date(2025, 12, 15)
    assert add_months(date(2026, 12, 15), 1) == date(2027, 1, 15)
    assert resolve_date("geçen ay", datetime(2026, 3, 31, 9, tzinfo=UTC), IST) == date(2026, 2, 28)


def test_reference_day_is_taken_in_the_timezone():
    late = datetime(2026, 1, 31, 22, 30, tzinfo=UTC)  # already Feb 1, 01:30 in Istanbul
    assert resolve_date("today", late, IST) == date(2026, 2, 1)
    assert resolve_date("today", late, "UTC") == date(2026, 1, 31)
    assert resolve_date("today", late, "America/New_York") == date(2026, 1, 31)
    early = datetime(2026, 6, 15, 2, 0, tzinfo=UTC)  # Jun 14, 22:00 in New York (EDT)
    assert resolve_date("today", early, "America/New_York") == date(2026, 6, 14)


def test_naive_occurred_at_is_utc():
    assert resolve_date("today", datetime(2026, 1, 31, 22, 30), IST) == date(2026, 2, 1)


def test_valid_from_is_aware_start_of_day():
    got = resolve_valid_from("yesterday", NOW, IST)
    assert got == datetime(2026, 11, 9, 21, 0, tzinfo=UTC)
    assert got.utcoffset().total_seconds() == 3 * 3600
    assert (got.hour, got.minute) == (0, 0)
    assert resolve_valid_from("nothing", NOW, IST) is None


def test_dst_spring_forward_and_fall_back():
    ny = "America/New_York"
    # 2026-03-08 is the spring-forward Sunday (EST -> EDT at 02:00).
    after = datetime(2026, 3, 9, 15, 0, tzinfo=UTC)
    yesterday = resolve_valid_from("yesterday", after, ny)
    assert (
        yesterday.date() == date(2026, 3, 8) and yesterday.utcoffset().total_seconds() == -5 * 3600
    )
    today = resolve_valid_from("today", after, ny)
    assert today.utcoffset().total_seconds() == -4 * 3600
    # A 23 hour day: "tomorrow" from Mar 7 is still a calendar day, not +24h.
    assert resolve_date("tomorrow", datetime(2026, 3, 8, 3, 0, tzinfo=UTC), ny) == date(2026, 3, 8)
    # 2026-11-01 fall back (25 hour day): 7 days ago from Nov 8 is Nov 1.
    assert resolve_date("last week", datetime(2026, 11, 8, 17, tzinfo=UTC), ny) == date(2026, 11, 1)
    # Same wall-clock midnight on both sides of the change, different offsets.
    assert (
        resolve_valid_from("5 days ago", datetime(2026, 11, 3, 17, tzinfo=UTC), ny)
        .utcoffset()
        .total_seconds()
        == -4 * 3600
    )
    assert (
        resolve_valid_from("today", datetime(2026, 11, 3, 17, tzinfo=UTC), ny)
        .utcoffset()
        .total_seconds()
        == -5 * 3600
    )
