"""Operator commands behind Remote Manager's actions (deploy/rm-app.toml).

    python -m archive.ops consolidate <person_id>   enqueue a consolidation job for one person
    python -m archive.ops invariants                read-only I1..I9 check on every active tenant
    python -m archive.ops eval-seed                 seed eval on the DEV cluster (fictional data)
    python -m archive.ops drop-tenant <person_id> --yes   DROP that person's database (irreversible)
    python -m archive.ops policy list                     every policy key, its value and default
    python -m archive.ops policy get <key>                one key (value as JSON)
    python -m archive.ops policy set <key> <json> --reason "..."   change a key (audited)
    python -m archive.ops policy history [key]            who changed what, when and why

Output names databases (`<prefix>_p_<hash>`), never person ids or memory content.
"""

from __future__ import annotations

import asyncio
import getpass
import json
import os
import sys
import time

from archive.config import Settings, get_settings

DEV_CLUSTER = {  # not secrets: the dev cluster holds fictional data only (RULES R18)
    "ARCHIVE_PG_HOST": "127.0.0.1",
    "ARCHIVE_PG_PORT": "5434",
    "ARCHIVE_PG_USER": "archive_dev",
    "ARCHIVE_PG_PASSWORD": "archive_dev",
}


def eval_prefix(now: float | None = None) -> str:
    """`archive_t_<4 hex day>e5ed`: day-stamped so scripts/drop_test_dbs.py can clean it."""
    day = int((time.time() if now is None else now) // 86400) & 0xFFFF
    return f"archive_t_{day:04x}e5ed"


async def consolidate(person_id: str) -> int:
    from archive.contracts import ConsolidateRequest
    from archive.core import Archive

    archive = await Archive.connect()
    try:
        tenant = await archive.router.tenant(person_id)
        if tenant is None or tenant.status != "active":
            print("no active tenant for that person id (nothing provisioned)", file=sys.stderr)
            return 1
        brain = await archive.for_person(person_id)
        ref = await brain.consolidate(ConsolidateRequest())
        print(f"enqueued consolidate job {ref.job_id} for {archive.router.db_name_for(person_id)}")
        return 0
    except NotImplementedError as exc:
        print(f"consolidation is not built yet ({exc})", file=sys.stderr)
        return 2
    finally:
        await archive.close()


async def invariants() -> int:
    from archive.core import Archive
    from archive.store.invariants import explain_invariants

    archive = await Archive.connect()
    bad = 0
    try:
        for t in await archive.router.tenants("active"):
            brain = await archive.for_person(t.person_id)
            async with brain.pool.connection() as conn:
                found = await explain_invariants(conn)
            print(f"{t.db_name}: " + ("ok" if not found else " ".join(sorted(found))))
            bad += bool(found)
    finally:
        await archive.close()
    print(f"{bad} tenant(s) with violations")
    return 1 if bad else 0


async def drop_tenant(person_id: str) -> int:
    from archive.core import Archive

    archive = await Archive.connect()
    try:
        tenant = await archive.router.tenant(person_id)
        if tenant is None or tenant.status == "deleted":
            print("no such tenant (nothing dropped)", file=sys.stderr)
            return 1
        await archive.router.drop(person_id)
        print(f"dropped {tenant.db_name}")
        return 0
    finally:
        await archive.close()


async def policy_command(args: list[str], settings: Settings | None = None) -> int:
    """`policy list | get <key> | set <key> <json> --reason ... | history [key]` (ADR-0011)."""
    from archive import policy
    from archive.errors import ValidationFailed

    settings = settings or get_settings()
    try:
        if args == ["list"]:
            for e in await policy.list_all(settings=settings):
                mark = "default" if e.is_default else "set"
                print(f"{e.key} = {json.dumps(e.value, ensure_ascii=False)}  [{mark}]")
            return 0
        if len(args) == 2 and args[0] == "get":
            entries = {e.key: e for e in await policy.list_all(settings=settings)}
            if args[1] not in entries:
                raise ValidationFailed(f"unknown policy key {args[1]!r}")
            print(json.dumps(entries[args[1]].value, ensure_ascii=False))
            return 0
        if args[:1] == ["set"] and len(args) == 5 and args[3] == "--reason":
            try:
                value = json.loads(args[2])
            except ValueError:
                raise ValidationFailed("the value must be JSON (quote strings: '\"x\"')") from None
            who = f"cli:{getpass.getuser()}"
            old, new, changed = await policy.set_value(
                args[1], value, changed_by=who, reason=args[4], settings=settings
            )
            print(f"{args[1]}: {json.dumps(old)} -> {json.dumps(new)}" if changed else "unchanged")
            return 0
        if args[:1] == ["history"] and len(args) <= 2:
            rows = await policy.history(args[1] if len(args) == 2 else None, settings=settings)
            for h in rows:
                print(
                    f"{h.changed_at:%Y-%m-%d %H:%M:%S} {h.key} {json.dumps(h.old_value)} -> "
                    f"{json.dumps(h.new_value)} by {h.changed_by}: {h.reason}"
                )
            return 0
    except ValidationFailed as exc:
        print(exc.message, file=sys.stderr)
        return 1
    print(__doc__, file=sys.stderr)
    return 2


def eval_seed() -> int:
    # explicit test env: this runs as the archive user on the production box (H-2 guard)
    os.environ.update(DEV_CLUSTER | {"ARCHIVE_DB_PREFIX": eval_prefix(), "ARCHIVE_ENV": "test"})
    from evals.run import main as run

    out = os.environ.get("ARCHIVE_EVAL_OUT", "/srv/archive/data/eval-seed.md")
    return run(["--suite", "seed", "--target", "library", "--out", out])


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["consolidate"] and len(args) == 2:
        return asyncio.run(consolidate(args[1]))
    if args == ["invariants"]:
        return asyncio.run(invariants())
    if args == ["eval-seed"]:
        return eval_seed()
    if args[:1] == ["policy"]:
        return asyncio.run(policy_command(args[1:]))
    if args[:1] == ["drop-tenant"] and len(args) == 3 and args[2] == "--yes":
        return asyncio.run(drop_tenant(args[1]))
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
