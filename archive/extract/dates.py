"""Relative date resolution for extraction (English and Turkish). Owner: T-031.

Learnings state facts like "Ayla moved to Ankara yesterday". The date they
mean is relative to when the outcome happened (`occurred_at`), not to the
wall clock at extraction time (a job may run hours or days later). This
module resolves such expressions against `occurred_at`, read as a calendar
date in the configured timezone, and returns the start of that day as an
aware datetime.

| Expression (en / tr) | Resolves to |
|---|---|
| today / bugün | the reference day |
| yesterday / dün | reference day - 1 |
| day before yesterday / evvelsi gün | reference day - 2 |
| tomorrow / yarın | reference day + 1 |
| N days ago / N gün önce | reference day - N |
| last week / geçen hafta | reference day - 7 (same weekday) |
| last month / geçen ay | same day of the previous month, clamped to its last day |
| next DAY / gelecek, önümüzdeki DAY | first such weekday strictly after the reference day |

All arithmetic is on calendar dates, so DST shifts and month or year
boundaries cannot skew it; only the final start-of-day is zone-aware. When a
text holds several expressions the first one wins. Matching runs on text
folded with `archive.graph.casefold.fold` (R15), so `Dün`, `DÜN`, `Yarın` and
`yarin` all work.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from archive.graph.casefold import fold

_EN_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_TR_DAYS = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]

_EN_FOLDED = [fold(d) for d in _EN_DAYS]
_TR_FOLDED = [fold(d) for d in _TR_DAYS]  # Monday first, like date.weekday()

# Raw Turkish adverbs, for rules that must accept them in running text.
TURKISH_WHEN = (
    r"(?i:dün|bugün|yarın|evvelsi\s+gün|geçen\s+(?:hafta|ay)|\d+\s+gün\s+önce|"
    r"(?:gelecek|önümüzdeki)\s+(?:" + "|".join(sorted(_TR_DAYS, key=len, reverse=True)) + "))"
)


def add_months(day: date, months: int) -> date:
    """`day` shifted by whole months, the day of month clamped to the target month."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _shift_days(n: int) -> Callable[[date, re.Match[str]], date]:
    return lambda ref, _m: ref + timedelta(days=n)


def _days_ago(ref: date, match: re.Match[str]) -> date:
    return ref - timedelta(days=int(match.group("n")))


def _next_weekday(ref: date, match: re.Match[str]) -> date:
    word = match.group("day")
    names = _EN_FOLDED if word in _EN_FOLDED else _TR_FOLDED
    ahead = (names.index(word) - ref.weekday()) % 7 or 7
    return ref + timedelta(days=ahead)


def _alt(words: list[str]) -> str:
    return "|".join(sorted((fold(w) for w in words), key=len, reverse=True))


# (pattern over folded text, resolver). Patterns never overlap in meaning.
_RULES: list[tuple[re.Pattern[str], Callable[[date, re.Match[str]], date]]] = [
    (re.compile(p), fn)
    for p, fn in [
        (r"\bday before yesterday\b", _shift_days(-2)),
        (r"\bevvelsi gün\b", _shift_days(-2)),
        (r"\byesterday\b", _shift_days(-1)),
        (r"\bdün\b", _shift_days(-1)),
        (r"\btoday\b", _shift_days(0)),
        (r"\bbugün\b", _shift_days(0)),
        (r"\btomorrow\b", _shift_days(1)),
        (r"\byarin\b", _shift_days(1)),
        (r"\blast week\b", _shift_days(-7)),
        (r"\bgeçen hafta\b", _shift_days(-7)),
        (r"\blast month\b", lambda ref, _m: add_months(ref, -1)),
        (r"\bgeçen ay\b", lambda ref, _m: add_months(ref, -1)),
        (r"\b(?P<n>\d+) days? ago\b", _days_ago),
        (r"\b(?P<n>\d+) gün önce\b", _days_ago),
        (rf"\bnext (?P<day>{_alt(_EN_DAYS)})\b", _next_weekday),
        (rf"\b(?:gelecek|önümüzdeki) (?P<day>{_alt(_TR_DAYS)})\b", _next_weekday),
    ]
]


def resolve_date(text: str, occurred_at: datetime, timezone: str) -> date | None:
    """The calendar date the first relative expression in `text` means, else None.

    `occurred_at` is converted to `timezone` first (a naive value is taken as
    UTC), so 23:30 UTC on Jan 31 is already Feb 1 in Istanbul.
    """
    aware = occurred_at if occurred_at.tzinfo else occurred_at.replace(tzinfo=UTC)
    ref = aware.astimezone(ZoneInfo(timezone)).date()
    folded = " ".join(fold(text).split())
    best: tuple[int, date] | None = None
    for pattern, resolve in _RULES:
        match = pattern.search(folded)
        if match and (best is None or match.start() < best[0]):
            best = (match.start(), resolve(ref, match))
    return best[1] if best else None


def start_of_day(day: date, timezone: str) -> datetime:
    """Midnight starting `day` in `timezone`, as an aware datetime."""
    return datetime.combine(day, time.min, tzinfo=ZoneInfo(timezone))


def resolve_valid_from(text: str, occurred_at: datetime, timezone: str) -> datetime | None:
    """`resolve_date` as the start of that day in `timezone`, or None."""
    day = resolve_date(text, occurred_at, timezone)
    return None if day is None else start_of_day(day, timezone)


__all__ = ["TURKISH_WHEN", "add_months", "resolve_date", "resolve_valid_from", "start_of_day"]
