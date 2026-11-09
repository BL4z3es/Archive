"""`python -m archive.healthcheck`: easy-deploy's `health_check` hook (ADR-0009).

Exit 0 when healthy, else exit 1 with one line saying why. Healthy means:
0. the settings load, and under `ARCHIVE_ENV=production` they are production
   settings (socket host, port not 5434, no password, prefix `archive`, a real
   embedder; H-2), so a mis-edited env file fails the deploy;
1. the control database answers;
2. the configured embedder loads and returns a vector of its dimension;
3. one round trip on the canary tenant (`ARCHIVE_CANARY_PERSON`, default
   `archive-canary`): provisioned, migrated to the code's version, its `self`
   entity present. The canary holds no memory, only its empty schema.
Prints no person ids except the canary's and no memory content.
"""

from __future__ import annotations

import asyncio
import os
import sys

CANARY = os.environ.get("ARCHIVE_CANARY_PERSON", "archive-canary")


def settings_problem() -> str | None:
    """None if the settings load and, in production, are production settings."""
    from archive.config import ConfigError, get_settings, production_problems

    try:
        settings = get_settings()
    except ConfigError as exc:
        return str(exc)
    except Exception as exc:  # pydantic ValidationError text can echo values: type only
        return f"settings invalid: {type(exc).__name__}"
    if settings.env == "production":
        problems = production_problems(settings)
        if problems:
            return "not production settings: " + "; ".join(problems)
    return None


async def check() -> str | None:
    from archive.config import get_settings
    from archive.core import Archive
    from archive.store import migrate

    settings = get_settings()
    try:
        archive = await Archive.connect(settings)
    except Exception as exc:
        return f"control database {settings.control_db} unreachable: {type(exc).__name__}"
    try:
        if archive.embedder is None:
            return "no embedder configured"
        try:
            vec = await archive.embedder.embed_query("health")
        except Exception as exc:
            return f"embedder {settings.embedder} failed to load: {type(exc).__name__}"
        if len(vec) != archive.embedder.dim:
            return f"embedder returned dim {len(vec)}, expected {archive.embedder.dim}"
        brain = await archive.for_person(CANARY)
        async with brain.pool.connection() as conn:
            version = await migrate.current_version(conn)
            cur = await conn.execute("SELECT count(*) FROM entities WHERE kind = 'self'")
            selves = (await cur.fetchone())[0]
        expected = migrate.latest_version("tenant")
        if version != expected:
            return f"canary tenant at schema {version}, code expects {expected}"
        if selves != 1:
            return f"canary tenant has {selves} self entities"
        return None
    except Exception as exc:
        return f"canary round trip failed: {type(exc).__name__}"
    finally:
        await archive.close()


def main() -> int:
    reason = settings_problem() or asyncio.run(check())
    if reason:
        print(f"unhealthy: {reason}", file=sys.stderr)
        return 1
    print("healthy")
    return 0


if __name__ == "__main__":
    sys.exit(main())
