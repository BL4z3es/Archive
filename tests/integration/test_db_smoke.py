import psycopg
from psycopg import sql


def test_create_database_inherits_utf8_and_extensions(test_settings, db_prefix):
    name = f"{db_prefix}_smoke"
    with psycopg.connect(test_settings.dsn("postgres"), autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        with psycopg.connect(test_settings.dsn(name)) as conn:
            assert conn.execute("SHOW server_encoding").fetchone()[0] == "UTF8"
            exts = {r[0] for r in conn.execute("SELECT extname FROM pg_extension")}
            assert {"vector", "pg_trgm", "pgcrypto"} <= exts
            tsv = conn.execute("SELECT to_tsvector('simple', 'İstanbul')::text").fetchone()[0]
            assert tsv == "'istanbul':1"
    finally:
        with psycopg.connect(test_settings.dsn("postgres"), autocommit=True) as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )
