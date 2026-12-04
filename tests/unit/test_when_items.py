"""T-117 experiments: relative time phrases -> date windows; "A and B" -> item queries."""

from datetime import datetime

from archive.limbo.conjunctions import split_and
from archive.limbo.when import node_time, time_windows

NOW = datetime(2023, 4, 1, 16, 8)  # a Saturday


def days(text):
    return [(a.date().isoformat(), b.date().isoformat()) for a, b in time_windows(text, NOW)]


def test_relative_phrases_become_windows():
    assert days("What did I buy four weeks ago?") == [("2023-02-25", "2023-03-11")]
    assert days("lunch last Tuesday") == [("2023-03-20", "2023-03-30")]
    ((start, end),) = days("events in the past month")
    assert end == "2023-04-01" and start < "2023-03-02"
    assert days("What day of the week did I meet Juan?") == []
    assert days("yesterday") == [("2023-03-29", "2023-04-01")]


def test_windows_never_end_in_the_future_and_ignore_timezones():
    from datetime import UTC

    for a, b in time_windows("this month and a week ago", NOW.replace(tzinfo=UTC)):
        assert a <= b <= NOW
    assert node_time({"at": "2023-03-01T10:00:00+00:00"}) == datetime(2023, 3, 1, 10)
    assert node_time({"at": "bad"}) is None and node_time({}) is None


def test_split_and_items():
    assert split_and("How much did I spend on car wash and parking ticket?") == [
        "How much did I spend on car wash?",
        "How much did I spend on parking ticket?",
    ]
    assert split_and("Who became a parent first, Tom or Alex?") == [
        "Who became a parent first, Tom?",
        "Who became a parent first, Alex?",
    ]
    assert split_and("I went to Paris, and I loved it.") == []
    assert split_and("What did I eat?") == []
