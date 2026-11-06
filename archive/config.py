"""Settings from the environment (and `.env`), prefix `ARCHIVE_`.

Defaults point at the dev cluster on loopback (role and password `archive_dev`,
not a secret, RULES R18), so a worker clone works after `cp .env.example .env`
or with no `.env` at all. Production overrides every
database setting in `/etc/archive/archive.env` (socket host, peer auth).
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ARCHIVE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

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
