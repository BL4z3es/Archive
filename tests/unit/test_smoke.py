from archive.config import Settings, get_settings
from tests.conftest import make_test_prefix


def test_settings_defaults_point_at_dev_cluster(monkeypatch):
    for key in ("ARCHIVE_PG_HOST", "ARCHIVE_PG_PORT", "ARCHIVE_DB_PREFIX"):
        monkeypatch.delenv(key, raising=False)
    s = Settings(_env_file=None)
    assert (s.pg_host, s.pg_port, s.db_prefix) == ("127.0.0.1", 5434, "archive_dev")
    assert s.control_db == "archive_dev_control"


def test_dsn_tcp_and_socket():
    tcp = Settings(_env_file=None, pg_host="127.0.0.1", pg_password="pw").dsn("x")
    assert "host=127.0.0.1" in tcp and "dbname=x" in tcp and "password=pw" in tcp
    sock = Settings(
        _env_file=None,
        pg_host="/var/run/postgresql",
        pg_port=5433,
        pg_user="archive",
        pg_password="",
    )
    dsn = sock.dsn("archive_control")
    assert "host=/var/run/postgresql" in dsn and "port=5433" in dsn and "password" not in dsn


def test_tokens_split():
    assert Settings(_env_file=None, service_tokens=" a, ,b ").tokens == ["a", "b"]


def test_get_settings_cached():
    assert get_settings() is get_settings()


def test_test_prefix_shape():
    p = make_test_prefix(now=86400 * 20398)
    assert p.startswith("archive_t_4fae") and len(p) == len("archive_t_") + 8


def _janitor():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "scripts" / "drop_test_dbs.py"
    spec = importlib.util.spec_from_file_location("drop_test_dbs", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_janitor_age_from_name():
    j = _janitor()
    day = 20398
    now = day * 86400 + 3600  # 01:00 on that day
    name = make_test_prefix(now=(day - 1) * 86400) + "_p_abc"  # created yesterday
    assert not j.is_old(name, 24 * 3600, now)  # yesterday ended 1 h ago
    assert j.is_old(name, 1800, now)
    assert not j.is_old("archive_t_manual", 3600, now)
    assert j.is_old("archive_t_manual", 0, now)
    assert j.parse_duration("24h") == 86400 and j.parse_duration("2d") == 172800
