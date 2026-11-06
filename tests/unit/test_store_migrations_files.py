"""Static checks on migration files (RULES R17: expand-only)."""

from __future__ import annotations

import re

import pytest

from archive.store import migrate

FORBIDDEN = re.compile(r"\b(DROP|RENAME)\b", re.IGNORECASE)


def _code(text: str) -> str:
    return "\n".join(line.split("--", 1)[0] for line in text.splitlines())


def offending(text: str) -> list[str]:
    if re.search(r"-- contract-phase:[ \t]*\S", text):
        return []
    return FORBIDDEN.findall(_code(text))


@pytest.mark.parametrize("kind", ["control", "tenant"])
def test_migrations_are_expand_only(kind):
    files = migrate.discover(kind)
    assert files, f"no {kind} migrations"
    for mig in files:
        assert offending(mig.sql) == [], f"{mig.path.name}: DROP/RENAME needs -- contract-phase:"


def test_guard_catches_drop_and_rename_and_allows_contract_phase():
    assert offending("ALTER TABLE t DROP COLUMN x;") == ["DROP"]
    assert offending("alter table t rename column a to b;") == ["rename"]
    assert offending("-- we never DROP anything\nCREATE TABLE t (x int);") == []
    assert (
        offending("-- contract-phase: stopped using x in T-031\nALTER TABLE t DROP COLUMN x;") == []
    )
    assert offending("-- contract-phase:\nALTER TABLE t DROP COLUMN x;") == ["DROP"]


def test_versions_are_contiguous_and_named():
    for kind in ("control", "tenant"):
        versions = [m.version for m in migrate.discover(kind)]
        assert versions == list(range(1, len(versions) + 1))


def test_discover_rejects_bad_names(tmp_path):
    (tmp_path / "1_bad.sql").write_text("")
    with pytest.raises(migrate.MigrationError):
        migrate.discover("tenant", tmp_path)
