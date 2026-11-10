"""Settings from the environment (and `.env`), prefix `ARCHIVE_`.

Defaults point at the dev cluster on loopback (role and password `archive_dev`,
not a secret, RULES R18), so a worker clone works after `cp .env.example .env`
or with no `.env` at all. Production overrides every
database setting in `/etc/archive/archive.env` (socket host, peer auth).

Settings fail closed (H-2). `ARCHIVE_ENV` is `dev` (default), `test` or
`production`. In production, construction refuses dev-cluster settings (a TCP
host, port 5434, a password, a prefix other than `archive`, the fake embedder).
In dev and test it refuses a process that looks like production without the
env: the OS user is `archive`, or `/etc/archive/archive.env` exists and
`ARCHIVE_ENV` is not set. Errors name the field and never print a secret value.
"""

from __future__ import annotations

import getpass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PRODUCTION_USER = "archive"
PRODUCTION_ENV_FILE = Path("/etc/archive/archive.env")


class ConfigError(RuntimeError):
    """Settings refused to load. Not a ValueError, so pydantic never echoes input values."""


def current_user() -> str:
    """OS user of this process (tests monkeypatch this)."""
    try:
        return getpass.getuser()
    except (KeyError, OSError):  # no passwd entry for the uid (some containers)
        return ""


def production_env_file() -> Path:
    """Where production settings live (tests monkeypatch this)."""
    return PRODUCTION_ENV_FILE


def production_problems(s: Settings) -> list[str]:
    """What makes `s` unfit for production, naming fields only (never values)."""
    problems = []
    if not s.pg_host.startswith("/"):
        problems.append("ARCHIVE_PG_HOST must be a unix socket directory (starts with /), not TCP")
    if s.pg_port == 5434:
        problems.append("ARCHIVE_PG_PORT must not be 5434 (the dev cluster)")
    if s.pg_password is not None and s.pg_password.get_secret_value():
        problems.append("ARCHIVE_PG_PASSWORD must be empty (peer auth)")
    if s.db_prefix != "archive":
        problems.append("ARCHIVE_DB_PREFIX must be 'archive'")
    if s.embedder == "fake" or s.embedder.startswith("fake:"):
        problems.append("ARCHIVE_EMBEDDER must not be the fake embedder")
    return problems


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ARCHIVE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["dev", "test", "production"] = "dev"

    # database
    pg_host: str = "127.0.0.1"  # a hostname, an IP, or a unix-socket directory
    pg_port: int = 5434
    pg_user: str = "archive_dev"
    pg_password: SecretStr | None = SecretStr("archive_dev")  # empty = none (peer auth)
    db_prefix: str = "archive_dev"
    auto_provision: bool = True
    pool_min: int = 0
    pool_max: int = 4
    pool_cache: int = 64
    # tenant connection pools (T-026, archive/tenancy/pools.py). The cap is per process:
    # the API and the worker each get one, so 2 x cap + control pools stays well under
    # the cluster's max_connections (100).
    tenant_pool_cap: int = 30
    tenant_pool_max_size: int = 4
    tenant_pool_idle_seconds: float = 30.0
    tenant_pool_wait_seconds: float = 30.0
    # T-027: how long a process trusts its cached policy rows before re-reading the control db
    policy_cache_seconds: float = 30.0
    connect_timeout: int = 5
    require_db: bool = False

    # service
    host: str = "127.0.0.1"
    port: int = 8795
    service_tokens: str = ""
    workers: int = 1
    job_lease_seconds: int = 120

    # models
    embedder: str = "fake"
    extractor_base_url: str = ""
    extractor_model: str = ""
    extractor_api_key: SecretStr | None = None
    extractor_timeout: float = 30.0

    # entity resolution (T-011)
    resolve_trgm_threshold: float = Field(0.55, ge=0, le=1)
    resolve_vector_threshold: float = Field(0.85, ge=0, le=1)

    # nightly consolidation
    consolidate_at: str = "03:30"
    timezone: str = "Europe/Istanbul"

    @model_validator(mode="after")
    def _fail_closed(self) -> Settings:
        if self.env == "production":
            problems = production_problems(self)
            if problems:
                raise ConfigError(
                    "ARCHIVE_ENV=production refuses these settings: " + "; ".join(problems)
                )
            return self
        if "env" in self.model_fields_set:
            # dev or test stated explicitly (the RM eval action, a test): a deliberate
            # choice. The services cannot be here: their units force production.
            return self
        reasons = []
        if current_user() == PRODUCTION_USER:
            reasons.append(f"the OS user is {PRODUCTION_USER}")
        if production_env_file().exists():
            reasons.append(f"{production_env_file()} exists")
        if reasons:
            raise ConfigError(
                "ARCHIVE_ENV is not set on what looks like a production box ("
                + "; ".join(reasons)
                + "): set ARCHIVE_ENV=production with the production settings"
            )
        return self

    @property
    def control_db(self) -> str:
        return f"{self.db_prefix}_control"

    @property
    def tokens(self) -> list[str]:
        return [t.strip() for t in self.service_tokens.split(",") if t.strip()]

    def dsn(self, dbname: str) -> str:
        """libpq conninfo for `dbname`; works for a TCP host and a socket directory."""
        from psycopg.conninfo import make_conninfo  # lazy: `import archive` needs no libpq

        params: dict[str, str | int] = {
            "host": self.pg_host,
            "port": self.pg_port,
            "user": self.pg_user,
            "dbname": dbname,
            "connect_timeout": self.connect_timeout,
            "application_name": "archive",
        }
        password = self.pg_password.get_secret_value() if self.pg_password else ""
        if password:
            params["password"] = password
        return make_conninfo(**params)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
