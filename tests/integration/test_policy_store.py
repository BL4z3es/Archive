"""The policy store on a real control database: defaults, live change, TTL, history, CLI."""

from __future__ import annotations

import json

import psycopg
import pytest

from archive import Archive, policy
from archive.commit import scrubber
from archive.embed import FakeEmbedder
from archive.ops import policy_command
from archive.policy import store
from archive.policy.registry import REGISTRY, PolicyError


def wipe(settings) -> None:
    with psycopg.connect(settings.dsn(settings.control_db), autocommit=True) as c:
        c.execute("DELETE FROM policy")
        c.execute("DELETE FROM policy_history")
    policy.clear_cache()


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))  # migrates control
    wipe(test_settings)
    policy.bind(test_settings)
    yield a
    wipe(test_settings)
    policy.bind(None)
    await a.close()


async def test_defaults_apply_when_the_table_is_empty(archive, test_settings):
    for key, spec in REGISTRY.items():
        assert await policy.get(key, settings=test_settings) == spec.default


async def test_set_value_changes_the_read_and_writes_history(archive, test_settings):
    old, new, changed = await policy.set_value(
        "limits.recall_words",
        5,
        changed_by="tester",
        reason="shrink for a test",
        settings=test_settings,
    )
    assert (old, new, changed) == (64, 5, True)
    assert await policy.get("limits.recall_words", settings=test_settings) == 5
    [row] = await policy.history("limits.recall_words", settings=test_settings)
    assert (row.old_value, row.new_value) == (64, 5)
    assert row.changed_by == "tester" and row.reason == "shrink for a test"
    assert row.changed_at is not None
    await policy.set_value(
        "limits.recall_words", 9, changed_by="b", reason="again", settings=test_settings
    )
    rows = await policy.history("limits.recall_words", settings=test_settings)
    assert [(r.old_value, r.new_value) for r in rows] == [(5, 9), (64, 5)]  # newest first
    assert len(await policy.history(settings=test_settings)) == 2
    # the same value again is not a change and writes no history
    again = await policy.set_value(
        "limits.recall_words", 9, changed_by="b", reason="x", settings=test_settings
    )
    assert again == (9, 9, False)
    assert len(await policy.history(settings=test_settings)) == 2


async def test_refusals_write_nothing(archive, test_settings):
    bad = [
        ("limits.nope", 1, "r"),
        ("limits.recall_words", "7", "r"),
        ("forget.whole_words", "no", "r"),
        ("limits.recall_words", 7, "  "),
    ]
    for key, value, reason in bad:
        with pytest.raises(PolicyError):
            await policy.set_value(
                key, value, changed_by="t", reason=reason, settings=test_settings
            )
    assert await policy.history(settings=test_settings) == []
    assert await policy.get("limits.recall_words", settings=test_settings) == 64
    with pytest.raises(PolicyError):
        await policy.get("limits.nope", settings=test_settings)


async def test_change_from_another_process_shows_within_the_ttl(
    archive, test_settings, monkeypatch
):
    settings = test_settings.model_copy(update={"policy_cache_seconds": 30})
    assert await policy.get("limits.recall_words", settings=settings) == 64  # cached
    with psycopg.connect(test_settings.dsn(test_settings.control_db), autocommit=True) as c:
        c.execute(
            "INSERT INTO policy (key, value, updated_by) VALUES "
            "('limits.recall_words', '7', 'other-process')"
        )
    assert await policy.get("limits.recall_words", settings=settings) == 64  # still the cache
    now = store.time.monotonic()
    monkeypatch.setattr(store.time, "monotonic", lambda: now + 31)
    assert await policy.get("limits.recall_words", settings=settings) == 7  # TTL passed
    policy.clear_cache()
    assert await policy.get("limits.recall_words", settings=settings) == 7


async def test_ttl_is_configurable(archive, test_settings, monkeypatch):
    settings = test_settings.model_copy(update={"policy_cache_seconds": 2})
    await policy.get("limits.recall_words", settings=settings)
    with psycopg.connect(test_settings.dsn(test_settings.control_db), autocommit=True) as c:
        c.execute(
            "INSERT INTO policy (key, value, updated_by) VALUES ('limits.recall_words', '8', 'x')"
        )
    now = store.time.monotonic()
    monkeypatch.setattr(store.time, "monotonic", lambda: now + 3)
    assert await policy.get("limits.recall_words", settings=settings) == 8


async def test_unreachable_store_falls_back_to_defaults(test_settings):
    gone = test_settings.model_copy(update={"db_prefix": test_settings.db_prefix + "_nope"})
    policy.clear_cache()
    assert await policy.get("limits.recall_words", settings=gone) == 64
    assert await policy.get("forget.min_chars", settings=gone) == 3
    policy.clear_cache()


async def test_scrubber_window_follows_the_policy(archive, test_settings, monkeypatch):
    calls: list[int] = []
    real = scrubber._spans
    monkeypatch.setattr(scrubber, "_spans", lambda t: (calls.append(len(t)), real(t))[1])
    await policy.get("limits.scrub_window_chars", settings=test_settings)
    scrubber.scrub("y" * 300)
    assert calls == [300]  # default window: one pass
    calls.clear()
    await policy.set_value(
        "limits.scrub_window_chars", 100, changed_by="t", reason="test", settings=test_settings
    )
    await policy.get("limits.scrub_window_chars", settings=test_settings)  # loads the row
    scrubber.scrub("y" * 300)
    assert len(calls) > 1 and max(calls) <= 100
    wipe(test_settings)


async def test_ops_policy_cli(archive, test_settings, capsys):
    assert await policy_command(["list"], test_settings) == 0
    out = capsys.readouterr().out
    assert "limits.recall_words = 64  [default]" in out and "forget.stopwords" in out
    args = ["set", "limits.recall_words", "12", "--reason", "cli test"]
    assert await policy_command(args, test_settings) == 0
    assert "limits.recall_words: 64 -> 12" in capsys.readouterr().out
    assert await policy_command(["get", "limits.recall_words"], test_settings) == 0
    assert json.loads(capsys.readouterr().out) == 12
    assert await policy_command(["history", "limits.recall_words"], test_settings) == 0
    out = capsys.readouterr().out
    assert "64 -> 12" in out and "by cli:" in out and "cli test" in out
    assert (
        await policy_command(["set", "forget.stopwords", '["a"]', "--reason", "r"], test_settings)
        == 0
    )
    capsys.readouterr()
    for bad in (
        ["set", "limits.nope", "1", "--reason", "r"],
        ["set", "limits.recall_words", "oops", "--reason", "r"],
        ["set", "limits.recall_words", '"7"', "--reason", "r"],
        ["get", "limits.nope"],
    ):
        assert await policy_command(bad, test_settings) == 1
        assert capsys.readouterr().err
    assert await policy_command(["set", "limits.recall_words", "3"], test_settings) == 2
    capsys.readouterr()
    assert await policy.get("limits.recall_words", settings=test_settings) == 12


async def test_ttl_falls_back_to_the_environment_then_30(test_settings, monkeypatch):
    monkeypatch.delenv("ARCHIVE_POLICY_CACHE_SECONDS", raising=False)
    assert store._ttl(test_settings) == 30
    monkeypatch.setenv("ARCHIVE_POLICY_CACHE_SECONDS", "5")
    assert store._ttl(test_settings) == 5
    monkeypatch.setenv("ARCHIVE_POLICY_CACHE_SECONDS", "junk")
    assert store._ttl(test_settings) == 30
    assert store._ttl(test_settings.model_copy(update={"policy_cache_seconds": 2})) == 2


async def test_a_row_with_the_wrong_type_falls_back_to_the_default(archive, test_settings):
    """A direct SQL edit that bypasses validation must not break reads (review finding)."""
    with psycopg.connect(test_settings.dsn(test_settings.control_db), autocommit=True) as c:
        c.execute(
            "INSERT INTO policy (key, value, updated_by) VALUES (%s, %s::jsonb, %s)",
            ("limits.recall_words", json.dumps("abc"), "direct edit"),
        )
    policy.clear_cache()
    default = REGISTRY["limits.recall_words"].default
    assert await policy.get("limits.recall_words", settings=test_settings) == default
