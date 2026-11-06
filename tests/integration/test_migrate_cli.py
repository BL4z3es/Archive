from __future__ import annotations

import subprocess
import sys

from archive.tenancy.router import TenantRouter


def run(settings, *args):
    env = {
        "ARCHIVE_PG_HOST": settings.pg_host,
        "ARCHIVE_PG_PORT": str(settings.pg_port),
        "ARCHIVE_PG_USER": settings.pg_user,
        "ARCHIVE_PG_PASSWORD": settings.pg_password.get_secret_value(),
        "ARCHIVE_DB_PREFIX": settings.db_prefix + "_cli",
        "PATH": "/usr/bin:/bin",
    }
    return subprocess.run(
        [sys.executable, "-m", "archive.migrate", *args], env=env, capture_output=True, text=True
    )


async def test_cli_migrates_control_and_tenants(test_settings):
    cli_settings = test_settings.model_copy(update={"db_prefix": test_settings.db_prefix + "_cli"})
    r = TenantRouter(cli_settings)
    await r.open()
    await r.provision("cli-person")
    await r.close()
    out = run(test_settings, "--control", "--all-tenants")
    assert out.returncode == 0, out.stderr
    assert "1 tenant(s) up to date" in out.stdout
    status = run(test_settings, "--status")
    assert (
        status.returncode == 0 and "0 active or suspended tenant(s) with pending" in status.stdout
    )


def test_cli_fails_loudly_when_db_unreachable(test_settings):
    bad = test_settings.model_copy(update={"pg_port": 5499})
    out = run(bad, "--control", "--all-tenants")
    assert out.returncode == 1 and "FAILED" in out.stderr
