"""Relative time phrases in a task -> date windows (T-117 experiment, ADR-0017 draft).

"four weeks ago", "last Tuesday", "in the past two months", "yesterday" are resolved
against the task's time (Task.created_at). Limbo seeds memories whose time
(Node.attrs["at"], ISO 8601) falls in a window. English only; no LLM. Windows are
deliberately wide: a session usually reports an event a few days after it happened.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

UNIT_DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}
NUMBERS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "couple of": 2, "a couple of": 2, "few": 3, "a few": 3, "several": 4,
}  # fmt: skip
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_WORDS = sorted(NUMBERS, key=len, reverse=True)  # longest first: "a few" before "a"
_N = r"(\d+|" + "|".join(re.escape(w) for w in _WORDS) + ")"
_U = r"(day|week|month|year)s?"
AGO = re.compile(rf"\b{_N}\s+{_U}\s+(?:ago|back|before)\b", re.I)
SPAN = re.compile(rf"\b(?:past|last|previous|recent)\s+(?:{_N}\s+)?{_U}\b", re.I)
LAST_DAY = re.compile(r"\b(?:last|this past)\s+(" + "|".join(WEEKDAYS) + r")\b", re.I)
WEEKEND = re.compile(r"\b(?:last|this past)\s+weekend\b", re.I)
THIS = re.compile(r"\b(?:this|earlier this)\s+(week|month|year)\b", re.I)
YESTERDAY = re.compile(r"\byesterday\b", re.I)

Window = tuple[datetime, datetime]


def _n(word: str | None) -> float:
    if not word:
        return 1
    word = word.lower()
    return float(word) if word.isdigit() else NUMBERS.get(word, 1)


def time_windows(text: str, now: datetime) -> list[Window]:
    """Date windows (start, end), inclusive, for each relative time phrase in `text`."""
    now = now.replace(tzinfo=None)
    day = timedelta(days=1)
    out: list[Window] = []
    taken: list[tuple[int, int]] = []

    def free(m: re.Match) -> bool:
        return all(m.end() <= a or m.start() >= b for a, b in taken)

    def add(m: re.Match, start: datetime, end: datetime) -> None:
        taken.append((m.start(), m.end()))
        out.append((start, min(end, now)))

    for m in LAST_DAY.finditer(text):
        back = (now.weekday() - WEEKDAYS.index(m.group(1).lower())) % 7 or 7
        d = now - back * day
        add(m, d - 8 * day, d + 2 * day)  # that day, or the one a week earlier
    for m in WEEKEND.finditer(text):
        back = (now.weekday() - 5) % 7 or 7
        add(m, now - (back + 3) * day, now - (back - 2) * day)
    for m in AGO.finditer(text):
        if not free(m):
            continue
        span = _n(m.group(1)) * UNIT_DAYS[m.group(2).lower()]
        slack = max(3.0, 0.25 * span)
        add(m, now - (span + slack) * day, now - (span - slack) * day)
    for m in SPAN.finditer(text):
        if not free(m):
            continue
        span = _n(m.group(1)) * UNIT_DAYS[m.group(2).lower()]
        # "last week" also means the calendar week before this one
        span = span * 2 if not m.group(1) and m.group(2).lower() == "week" else span
        add(m, now - (span + max(3.0, 0.2 * span)) * day, now)
    for m in THIS.finditer(text):
        if free(m):
            add(m, now - UNIT_DAYS[m.group(1).lower()] * day, now)
    for m in YESTERDAY.finditer(text):
        add(m, now - 3 * day, now)
    return out


def node_time(attrs: dict) -> datetime | None:
    raw = attrs.get("at")
    if not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw).replace(tzinfo=None)
    except ValueError:
        return None
