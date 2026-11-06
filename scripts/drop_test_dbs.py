"""Janitor for test databases leaked on the dev cluster.

    env/bin/python scripts/drop_test_dbs.py --prefix archive_t_ --older-than 24h [--dry-run]

Drops only databases whose names start with `--prefix`, which itself must
start with `archive_t_`. Test session prefixes are `archive_t_<4 hex day><4 hex
random>` (tests/conftest.py), so a database's age comes from its name: one is
dropped only when its whole creation day ended more than `--older-than` ago.
Names that do not carry a day stamp are left alone unless `--older-than 0`.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archive.config import Settings  # noqa: E402

STAMP = re.compile(r"^archive_t_([0-9a-f]{4})[0-9a-f]{4}(?:_|$)")
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_duration(text: str) -> int:
    m = re.fullmatch(r"(\d+)([smhd]?)", text.strip())
    if not m:
        raise argparse.ArgumentTypeError(f"bad duration {text!r} (e.g. 24h, 2d, 0)")
    return int(m.group(1)) * UNITS[m.group(2) or "s"]


def is_old(name: str, older_than: int, now: float) -> bool:
    if older_than == 0:
        return True
    m = STAMP.match(name)
    if not m:
        return False
    today = int(now // 86400) & 0xFFFF
    days_ago = (today - int(m.group(1), 16)) & 0xFFFF
    day_end = now - (now % 86400) - (days_ago - 1) * 86400  # end of the creation day
    return now - day_end > older_than


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--prefix", default="archive_t_")
    p.add_argument("--older-than", type=parse_duration, default=parse_duration("24h"))
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    if not args.prefix.startswith("archive_t_"):
        print(f"refusing: prefix {args.prefix!r} does not start with archive_t_", file=sys.stderr)
        return 2

    settings = Settings()
    now = time.time()
    with psycopg.connect(settings.dsn("postgres"), autocommit=True) as conn:
        names = [
            r[0]
            for r in conn.execute(
                "SELECT datname FROM pg_database WHERE starts_with(datname, %s) ORDER BY 1",
                (args.prefix,),
            )
        ]
        doomed = [n for n in names if is_old(n, args.older_than, now)]
        for name in doomed:
            if not args.dry_run:
                conn.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
                )
            print(("would drop " if args.dry_run else "dropped ") + name)
    verb = "selected" if args.dry_run else "dropped"
    print(f"{len(doomed)} of {len(names)} matching databases {verb}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
