"""Migration runner for the control database and tenant databases.

Migrations are `migrations/<kind>/<NNNN>_<name>.sql`, applied in version
order, each in its own transaction together with its `schema_migrations` row.
A transaction-level advisory lock serialises concurrent runners on the same
database, so applying twice (or from two processes) is a no-op the second time.

EXPAND-ONLY RULE (RULES R17). easy-deploy rolls back by redeploying the
previous commit's code, but a migration that already ran stays applied. So a
migration may only add: tables, nullable columns, columns with defaults,
indexes, seed rows, or changes the previous commit's code tolerates. A rename
or a drop takes two deploys: first a deploy whose code stops using the thing,
then a later migration that drops it. Such a migration must carry a
`-- contract-phase: <the earlier deploy's commit or task>` comment; the test
suite fails on `DROP` or `RENAME` in any migration file without one.

The runner refuses to touch a database whose recorded version is higher than
the newest migration this code knows (a rollback to older code).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from psycopg import AsyncConnection

from archive.errors import ArchiveError

Kind = Literal["control", "tenant"]
MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
FILENAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
LOCK_KEY = 0x41524348  # "ARCH": advisory lock id for migrations

SCHEMA_MIGRATIONS = """
CREATE TABLE IF NOT EXISTS schema_migrations (
  version    int PRIMARY KEY,
  name       text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now()
)
"""


class MigrationError(ArchiveError):
    code = "migration_error"


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    path: Path

    @property
    def sql(self) -> str:
        return self.path.read_text(encoding="utf-8")


def discover(kind: Kind, directory: Path | None = None) -> list[Migration]:
    """Migrations for `kind`, sorted by version; duplicate versions are an error."""
    base = directory if directory is not None else MIGRATIONS_DIR / kind
    found: dict[int, Migration] = {}
    for path in sorted(base.glob("*.sql")):
        m = FILENAME.match(path.name)
        if not m:
            raise MigrationError(f"bad migration file name: {path.name}")
        version = int(m.group(1))
        if version in found:
            raise MigrationError(f"duplicate migration version {version} in {base}")
        found[version] = Migration(version, m.group(2), path)
    return [found[v] for v in sorted(found)]


async def applied_versions(conn: AsyncConnection) -> list[int]:
    exists = await conn.execute("SELECT to_regclass('schema_migrations') IS NOT NULL")
    row = await exists.fetchone()
    if not row or not row[0]:
        return []
    cur = await conn.execute("SELECT version FROM schema_migrations ORDER BY version")
    return [r[0] for r in await cur.fetchall()]


async def apply(conn: AsyncConnection, kind: Kind, directory: Path | None = None) -> list[int]:
    """Apply pending migrations of `kind` to the connected database; return applied versions."""
    migrations = discover(kind, directory)
    known = migrations[-1].version if migrations else 0
    applied: list[int] = []
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))
        await conn.execute(SCHEMA_MIGRATIONS)
    done = set(await applied_versions(conn))
    if done and max(done) > known:
        raise MigrationError(
            f"database is at version {max(done)}, newer than this code's {known}: refusing"
        )
    for mig in migrations:
        if mig.version in done:
            continue
        async with conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))
            cur = await conn.execute(
                "SELECT 1 FROM schema_migrations WHERE version = %s", (mig.version,)
            )
            if await cur.fetchone():
                continue  # another runner applied it while we waited for the lock
            await conn.execute(mig.sql)
            await conn.execute(
                "INSERT INTO schema_migrations (version, name) VALUES (%s, %s)",
                (mig.version, mig.name),
            )
        applied.append(mig.version)
    return applied


async def current_version(conn: AsyncConnection) -> int:
    versions = await applied_versions(conn)
    return max(versions) if versions else 0


def latest_version(kind: Kind, directory: Path | None = None) -> int:
    migrations = discover(kind, directory)
    return migrations[-1].version if migrations else 0
