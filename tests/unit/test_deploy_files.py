"""Deploy files match ADR-0009 (T-022)."""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy"


def conf_values() -> dict[str, str]:
    out = subprocess.run(
        ["bash", "-c", f"set -e; source {DEPLOY / 'easy-deploy.conf'}; "
         "for v in NAME SERVICE_USER PREFIX BRANCH STACK PY_CHECK SERVICES PORT WRITABLE_DIRS "
         "ENV_FILE HEALTH_URLS; do printf '%s=%s\\n' \"$v\" \"${!v}\"; done; "
         "declare -F before_restart health_check on_install"],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line) | {
        "_hooks": " ".join(line for line in out.splitlines() if "=" not in line)
    }


def test_conf_parses_and_defines_adr_values():
    subprocess.run(["bash", "-n", str(DEPLOY / "easy-deploy.conf")], check=True)
    v = conf_values()
    assert v["NAME"] == "archive" and v["SERVICE_USER"] == "archive"
    assert v["PREFIX"] == "/srv/archive" and v["BRANCH"] == "main" and v["STACK"] == "python"
    assert v["PY_CHECK"] == "-c 'import archive.api.app'"
    assert v["SERVICES"] == "archive archive-worker" and v["PORT"] == "8795"
    assert v["WRITABLE_DIRS"] == "data" and v["ENV_FILE"] == "/etc/archive/archive.env"
    assert v["HEALTH_URLS"] == "http://127.0.0.1:8795/v1/health"
    for hook in ("before_restart", "health_check", "on_install"):
        assert hook in v["_hooks"]
    text = (DEPLOY / "easy-deploy.conf").read_text()
    assert '"$PY" -m archive.migrate --control --all-tenants' in text
    assert '"$PY" -m archive.healthcheck' in text
    assert text.count("require_production_env") >= 3  # defined + used by both hooks
    assert "ENV_FILE=/etc/archive/archive.env" in text  # required, created by make-env.sh
    assert "SITE=" not in re.sub(r"#.*", "", text)  # never public


@pytest.mark.parametrize(
    ("unit", "execstart"),
    [
        ("archive.service", "-m uvicorn archive.api.app:create_app --factory --host 127.0.0.1 "
                            "--port 8795 --no-proxy-headers"),
        ("archive-worker.service", "-m archive.worker"),
    ],
)  # fmt: skip
def test_units_have_required_keys(unit, execstart):
    text = (DEPLOY / unit).read_text()
    required = [
        "User=archive", "WorkingDirectory=/srv/archive",
        "EnvironmentFile=-/etc/archive/archive.env",
        "Environment=HF_HOME=/srv/archive/data/models", "postgresql@16-archive.service",
        "Wants=postgresql@16-archive.service", "ReadWritePaths=-/srv/archive/data",
        "NoNewPrivileges=true", "PrivateTmp=true", "ProtectSystem=strict", "ProtectHome=true",
        "ProtectKernelTunables=true", "ProtectKernelModules=true", "ProtectControlGroups=true",
        "RestrictSUIDSGID=true", "RestrictRealtime=true", "LockPersonality=true",
        f"ExecStart=/usr/bin/env ARCHIVE_ENV=production /srv/archive/env/bin/python {execstart}",
    ]  # fmt: skip
    for key in required:
        assert key in text, (unit, key)
    for key in ("ARCHIVE_PG_HOST=/var/run/postgresql", "ARCHIVE_PG_PORT=5433",
                "ARCHIVE_PG_USER=archive", "ARCHIVE_DB_PREFIX=archive"):  # fmt: skip
        assert f"Environment={key}" in text, (unit, key)  # never the dev defaults
    after = next(line for line in text.splitlines() if line.startswith("After="))
    assert "postgresql@16-archive.service" in after and "caddy" not in text


def test_rm_manifest():
    m = tomllib.loads((DEPLOY / "rm-app.toml").read_text())
    assert m["id"] == "archive" and m["icon"] == "database"
    assert m["upstream"] == "http://127.0.0.1:8795" and m["health"]["path"] == "/v1/health"
    assert set(m["units"]) == {"archive.service", "archive-worker.service"}
    assert [t["id"] for t in m["tabs"]] == ["overview"]
    assert m["tabs"][0]["blocks"] == ["status", "actions", "unit", "logs", "runs"]
    actions = {a["id"]: a for a in m["actions"]}
    assert set(actions) == {"deploy", "update", "migrate-status", "consolidate-now",
                            "invariants", "eval-seed", "policy-list"}  # fmt: skip
    assert actions["update"] == {"id": "update", "label": "Update", "steps": ["action:deploy"]}
    for aid, a in actions.items():
        if aid == "update":
            continue
        assert isinstance(a["argv"], list) and all(isinstance(x, str) for x in a["argv"])
        assert a["run_as"] == "archive", aid
        for el in a["argv"]:
            assert "{" not in el or re.fullmatch(r"\{[a-z_]+\}", el), (aid, el)
        assert not any(x in ("bash", "sh", "-c") for x in a["argv"]), aid
    for aid in ("deploy", "consolidate-now"):
        assert actions[aid].get("confirm"), aid
    assert {p["name"] for p in actions["consolidate-now"]["params"]} == {"person_id"}
    for aid in ("migrate-status", "consolidate-now", "invariants"):  # production, explicitly
        env = actions[aid]["env"]
        assert env["ARCHIVE_PG_PORT"] == "5433" and env["ARCHIVE_DB_PREFIX"] == "archive"


def test_make_env_script():
    import subprocess

    subprocess.run(["bash", "-n", str(DEPLOY / "make-env.sh")], check=True)
    text = (DEPLOY / "make-env.sh").read_text()
    assert "umask 027" in text and "chmod 0640" in text and "exit 0" in text  # idempotent


def test_workflow_deploy_job_enabled_and_no_containers():
    wf = (ROOT / ".github" / "workflows" / "deploy.yml").read_text()
    assert "uses: BL4z3es/easy-deploy/.github/workflows/deploy.yml@v1" in wf
    assert "needs: check" in wf and "if: github.ref == 'refs/heads/main'" in wf
    assert "secrets: inherit" in wf and not re.search(r"^\s*services:", wf, re.M)


def test_env_example_production_block_complete():
    lines = (ROOT / ".env.example").read_text().splitlines()
    prod = {ln[6:].split("=")[0] for ln in lines if ln.startswith("#PROD ")}
    dev = {ln.split("=")[0] for ln in lines if ln.startswith("ARCHIVE_")}
    assert dev <= prod | {"ARCHIVE_REQUIRE_DB", "ARCHIVE_POOL_MAX", "ARCHIVE_POOL_CACHE"}
    assert "#PROD ARCHIVE_PG_HOST=/var/run/postgresql" in lines
    assert "#PROD ARCHIVE_WORKERS=0" in lines  # jobs run in archive-worker.service
