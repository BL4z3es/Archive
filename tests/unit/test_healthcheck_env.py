"""archive.healthcheck asserts production settings under ARCHIVE_ENV=production (T-024)."""

from __future__ import annotations

import os

import pytest

from archive import config, healthcheck
from archive.config import get_settings

PROD = {
    "ARCHIVE_ENV": "production",
    "ARCHIVE_PG_HOST": "/var/run/postgresql",
    "ARCHIVE_PG_PORT": "5433",
    "ARCHIVE_PG_USER": "archive",
    "ARCHIVE_PG_PASSWORD": "",
    "ARCHIVE_DB_PREFIX": "archive",
    "ARCHIVE_EMBEDDER": "fastembed:some/model@abc:384",
}


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    for key in [k for k in os.environ if k.startswith("ARCHIVE_")]:
        monkeypatch.delenv(key)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "current_user", lambda: "someone")
    monkeypatch.setattr(config, "production_env_file", lambda: tmp_path / "absent.env")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def set_env(monkeypatch, **overrides):
    for key, value in (PROD | overrides).items():
        monkeypatch.setenv(key, value)


def test_production_settings_pass(monkeypatch):
    set_env(monkeypatch)
    assert healthcheck.settings_problem() is None


def test_dev_settings_pass_in_dev():
    assert healthcheck.settings_problem() is None


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"ARCHIVE_PG_HOST": "127.0.0.1"}, "ARCHIVE_PG_HOST"),
        ({"ARCHIVE_PG_PORT": "5434"}, "ARCHIVE_PG_PORT"),
        ({"ARCHIVE_PG_PASSWORD": "hunter2-pw"}, "ARCHIVE_PG_PASSWORD"),
        ({"ARCHIVE_DB_PREFIX": "archive_dev"}, "ARCHIVE_DB_PREFIX"),
        ({"ARCHIVE_EMBEDDER": "fake"}, "ARCHIVE_EMBEDDER"),
    ],
)
def test_production_with_dev_settings_is_unhealthy(monkeypatch, override, field):
    set_env(monkeypatch, **override)
    reason = healthcheck.settings_problem()
    assert reason and field in reason and "hunter2-pw" not in reason


def test_settings_problem_asserts_even_if_construction_guard_is_bypassed(monkeypatch):
    set_env(monkeypatch)
    ok = get_settings()
    bad = ok.model_copy(update={"pg_host": "127.0.0.1", "embedder": "fake"})
    monkeypatch.setattr("archive.config.get_settings", lambda: bad)
    reason = healthcheck.settings_problem()
    assert reason and "ARCHIVE_PG_HOST" in reason and "ARCHIVE_EMBEDDER" in reason


def test_production_box_without_env_is_unhealthy(monkeypatch):
    monkeypatch.setattr(config, "current_user", lambda: "archive")
    reason = healthcheck.settings_problem()
    assert reason and "ARCHIVE_ENV" in reason


def test_main_exits_nonzero_with_clear_message(monkeypatch, capsys):
    set_env(monkeypatch, ARCHIVE_PG_HOST="10.1.2.3")

    async def never():  # the database is not even tried
        raise AssertionError("check() must not run")

    monkeypatch.setattr(healthcheck, "check", never)
    assert healthcheck.main() == 1
    err = capsys.readouterr().err
    assert err.startswith("unhealthy: ") and "ARCHIVE_PG_HOST" in err and "10.1.2.3" not in err


def test_main_healthy_runs_the_database_check(monkeypatch, capsys):
    set_env(monkeypatch)

    async def ok():
        return None

    monkeypatch.setattr(healthcheck, "check", ok)
    assert healthcheck.main() == 0
    assert capsys.readouterr().out.strip() == "healthy"
