"""Settings fail closed outside dev and test (T-024, H-2)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from archive import config
from archive.config import ConfigError, Settings, production_problems

ROOT = Path(__file__).resolve().parents[2]
REAL_CURRENT_USER = config.current_user  # before the autouse patch
SECRET = "s3cret-pw-value"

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
    """No ARCHIVE_* from the real environment, no .env, not a production box."""
    import os

    for key in [k for k in os.environ if k.startswith("ARCHIVE_")]:
        monkeypatch.delenv(key)
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.setattr(config, "current_user", lambda: "someone")
    monkeypatch.setattr(config, "production_env_file", lambda: tmp_path / "absent.env")


def prod(monkeypatch, **overrides):
    for key, value in (PROD | overrides).items():
        monkeypatch.setenv(key, value)
    return Settings()


def test_default_env_is_dev():
    assert Settings().env == "dev"


def test_invalid_env_value_refused(monkeypatch):
    monkeypatch.setenv("ARCHIVE_ENV", "staging")
    with pytest.raises(Exception, match="env"):
        Settings()


def test_production_accepts_production_settings(monkeypatch):
    s = prod(monkeypatch)
    assert s.env == "production" and s.pg_host == "/var/run/postgresql"
    assert production_problems(s) == []


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"ARCHIVE_PG_HOST": "127.0.0.1"}, "ARCHIVE_PG_HOST"),
        ({"ARCHIVE_PG_HOST": "db.example.com"}, "ARCHIVE_PG_HOST"),
        ({"ARCHIVE_PG_HOST": "var/run/postgresql"}, "ARCHIVE_PG_HOST"),
        ({"ARCHIVE_PG_PORT": "5434"}, "ARCHIVE_PG_PORT"),
        ({"ARCHIVE_PG_PASSWORD": SECRET}, "ARCHIVE_PG_PASSWORD"),
        ({"ARCHIVE_DB_PREFIX": "archive_dev"}, "ARCHIVE_DB_PREFIX"),
        ({"ARCHIVE_DB_PREFIX": "archive_t_0000abcd"}, "ARCHIVE_DB_PREFIX"),
        ({"ARCHIVE_EMBEDDER": "fake"}, "ARCHIVE_EMBEDDER"),
        ({"ARCHIVE_EMBEDDER": "fake:64"}, "ARCHIVE_EMBEDDER"),
    ],
)
def test_production_refusals_name_the_field(monkeypatch, override, field):
    with pytest.raises(ConfigError, match=field):
        prod(monkeypatch, **override)


def test_production_refusal_never_prints_secret_values(monkeypatch):
    with pytest.raises(ConfigError) as err:
        prod(monkeypatch, ARCHIVE_PG_PASSWORD=SECRET, ARCHIVE_PG_HOST="10.9.8.7")
    text = str(err.value)
    assert SECRET not in text and "10.9.8.7" not in text
    assert "ARCHIVE_PG_PASSWORD" in text and "ARCHIVE_PG_HOST" in text  # all problems at once


def test_production_pure_defaults_refused(monkeypatch):
    monkeypatch.setenv("ARCHIVE_ENV", "production")  # nothing else: the dev defaults
    with pytest.raises(ConfigError) as err:
        Settings()
    for name in ("PG_HOST", "PG_PORT", "PG_PASSWORD", "DB_PREFIX", "EMBEDDER"):
        assert f"ARCHIVE_{name}" in str(err.value)


@pytest.mark.parametrize("env", ["dev", "test"])
def test_dev_and_test_allow_dev_cluster_settings(monkeypatch, env):
    monkeypatch.setenv("ARCHIVE_ENV", env)
    s = Settings()
    assert s.env == env and s.pg_port == 5434 and s.embedder == "fake"


def test_unset_env_refused_for_os_user_archive(monkeypatch):
    monkeypatch.setattr(config, "current_user", lambda: "archive")
    with pytest.raises(ConfigError, match="OS user is archive"):
        Settings()


@pytest.mark.parametrize("env", ["dev", "test"])
def test_explicit_dev_or_test_is_allowed_for_os_user_archive(monkeypatch, env):
    """The RM eval action runs as `archive` against the dev cluster with ARCHIVE_ENV=test."""
    monkeypatch.setattr(config, "current_user", lambda: "archive")
    monkeypatch.setenv("ARCHIVE_ENV", env)
    assert Settings().env == env


def test_unset_env_refused_when_production_env_file_exists(monkeypatch, tmp_path):
    present = tmp_path / "archive.env"
    present.write_text("")
    monkeypatch.setattr(config, "production_env_file", lambda: present)
    with pytest.raises(ConfigError, match="archive.env exists"):
        Settings()


@pytest.mark.parametrize("env", ["dev", "test"])
def test_explicit_env_allowed_when_production_env_file_exists(monkeypatch, tmp_path, env):
    present = tmp_path / "archive.env"
    present.write_text("")
    monkeypatch.setattr(config, "production_env_file", lambda: present)
    monkeypatch.setenv("ARCHIVE_ENV", env)
    assert Settings().env == env


def test_env_from_dotenv_counts_as_set(monkeypatch, tmp_path):
    present = tmp_path / "archive.env"
    present.write_text("")
    monkeypatch.setattr(config, "production_env_file", lambda: present)
    (tmp_path / ".env").write_text("ARCHIVE_ENV=dev\n")
    assert Settings().env == "dev"


def test_production_accepted_for_os_user_archive(monkeypatch):
    monkeypatch.setattr(config, "current_user", lambda: "archive")
    assert prod(monkeypatch).env == "production"


def test_real_current_user_helper(monkeypatch):
    import getpass

    monkeypatch.setattr(getpass, "getuser", lambda: "archive")
    assert REAL_CURRENT_USER() == "archive"

    def boom():
        raise KeyError("uid not in passwd")

    monkeypatch.setattr(getpass, "getuser", boom)
    assert REAL_CURRENT_USER() == ""


def test_deploy_files_set_production_env():
    for unit in ("archive.service", "archive-worker.service"):
        text = (ROOT / "deploy" / unit).read_text()
        # on the command line: EnvironmentFile= would override an Environment= line
        assert "ExecStart=/usr/bin/env ARCHIVE_ENV=production /srv/archive/env/bin/python" in text
        assert "Environment=ARCHIVE_ENV" not in text
    conf = (ROOT / "deploy" / "easy-deploy.conf").read_text()
    assert len(re.findall(r'ARCHIVE_ENV=production "\$PY" -m archive\.', conf)) == 2
    import tomllib

    m = tomllib.loads((ROOT / "deploy" / "rm-app.toml").read_text())
    for a in m["actions"]:
        if a["id"] in ("migrate-status", "consolidate-now", "invariants"):
            assert a["env"]["ARCHIVE_ENV"] == "production", a["id"]
    example = (ROOT / ".env.example").read_text().splitlines()
    assert "ARCHIVE_ENV=dev" in example and "#PROD ARCHIVE_ENV=production" in example
