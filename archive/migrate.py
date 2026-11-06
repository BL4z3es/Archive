"""Run migrations: what easy-deploy's `before_restart` hook calls (ADR-0009).

    python -m archive.migrate --control --all-tenants      apply everything pending
    python -m archive.migrate --status                     show versions, change nothing

Exits non-zero on any failure and prints which tenant failed. Every
migration is expand-only (RULES R17, see archive/store/migrate.py).
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from archive.config import get_settings
from archive.store import migrate
from archive.tenancy.router import TenantRouter, TenantUpgradeError


async def status(router: TenantRouter) -> int:
    latest = migrate.latest_version("tenant")
    async with router.control.connection() as conn:
        control = await migrate.current_version(conn)
    print(f"control {router.control_db}: {control} / {migrate.latest_version('control')}")
    pending = 0
    for t in await router.tenants(None):
        behind = t.schema_version < latest and t.status in ("active", "suspended")
        mark = "  (pending)" if behind else ""
        pending += bool(mark)
        print(f"tenant {t.db_name} [{t.status}]: {t.schema_version} / {latest}{mark}")
    print(f"{pending} active or suspended tenant(s) with pending migrations")
    return 0


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    router = TenantRouter(settings)
    await router.open(migrate_control=False)
    try:
        if args.status:
            return await status(router)
        if args.control:
            async with router.control.connection() as conn:
                applied = await migrate.apply(conn, "control")
            print(f"control {router.control_db}: applied {applied or 'nothing'}")
        if args.all_tenants:
            try:
                result = await router.upgrade_all()
            except TenantUpgradeError as exc:
                for pid, versions in exc.applied.items():
                    print(f"tenant {router.db_name_for(pid)}: applied {versions or 'nothing'}")
                for pid, error in exc.failures.items():
                    print(f"FAILED tenant {router.db_name_for(pid)}: {error}", file=sys.stderr)
                return 1
            for pid, versions in result.items():
                print(f"tenant {router.db_name_for(pid)}: applied {versions or 'nothing'}")
            print(f"{len(result)} tenant(s) up to date")
        return 0
    finally:
        await router.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Apply Archive migrations (expand-only, R17).")
    p.add_argument("--control", action="store_true", help="migrate the control database")
    p.add_argument("--all-tenants", action="store_true", help="migrate every active tenant")
    p.add_argument("--status", action="store_true", help="print versions, change nothing")
    args = p.parse_args(argv)
    if not (args.control or args.all_tenants or args.status):
        p.error("nothing to do: give --control, --all-tenants or --status")
    try:
        return asyncio.run(run(args))
    except Exception as exc:
        print(
            f"FAILED: {type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ''}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
