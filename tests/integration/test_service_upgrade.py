"""The service on a memory file and a machine from before vB5 (T-134, ADR-0023)."""

import sqlite3
from pathlib import Path

import numpy as np
import pytest

from archive import modelhome
from archive.embed.hashing import HashingEmbedder
from archive.service import daemon
from archive.service.config import Settings

# The schema of main before T-134 (schema 1), as deployed.
SCHEMA_1 = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE nodes (
  id TEXT NOT NULL, version INTEGER NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL,
  text TEXT NOT NULL DEFAULT '', lang TEXT NOT NULL DEFAULT 'und',
  attrs TEXT NOT NULL DEFAULT '{}', valid_from INTEGER NOT NULL, valid_to INTEGER,
  PRIMARY KEY (id, version));
CREATE UNIQUE INDEX nodes_current ON nodes(id) WHERE valid_to IS NULL;
CREATE INDEX nodes_kind ON nodes(kind) WHERE valid_to IS NULL;
CREATE TABLE vectors (node_id TEXT PRIMARY KEY, dim INTEGER NOT NULL, vec BLOB NOT NULL);
CREATE TABLE edges (
  id TEXT PRIMARY KEY, src TEXT NOT NULL, dst TEXT NOT NULL, relation TEXT NOT NULL,
  weight REAL NOT NULL CHECK (weight > 0 AND weight <= 1), attrs TEXT NOT NULL DEFAULT '{}',
  valid_from INTEGER NOT NULL, valid_to INTEGER);
CREATE INDEX edges_src ON edges(src) WHERE valid_to IS NULL;
CREATE INDEX edges_dst ON edges(dst) WHERE valid_to IS NULL;
CREATE TABLE episodes (
  id TEXT PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, task_id TEXT,
  occurred_at INTEGER NOT NULL, mentions TEXT NOT NULL DEFAULT '[]',
  attrs TEXT NOT NULL DEFAULT '{}');
CREATE INDEX episodes_time ON episodes(occurred_at, id);
CREATE INDEX episodes_task ON episodes(task_id, occurred_at);
CREATE TABLE access_log (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, node_id TEXT NOT NULL, at INTEGER NOT NULL,
  reason TEXT NOT NULL, task_id TEXT);
CREATE INDEX access_node ON access_log(node_id, seq);
CREATE VIRTUAL TABLE nodes_fts USING fts5(
  id UNINDEXED, body, tokenize = 'unicode61 remove_diacritics 0');
CREATE VIRTUAL TABLE episodes_fts USING fts5(
  id UNINDEXED, body, tokenize = 'unicode61 remove_diacritics 0');
"""


def old_home(tmp_path: Path) -> Settings:
    emb = HashingEmbedder()
    settings = Settings(home=tmp_path, embedder="hashing")
    vec = np.asarray(emb.embed(["Deploy window. Deploys happen on Friday"])[0], dtype="<f4")
    db = sqlite3.connect(settings.db_path)
    db.executescript(SCHEMA_1)
    db.executemany(
        "INSERT INTO meta VALUES (?, ?)",
        [("schema_version", "1"), ("embedder_id", emb.embedder_id), ("dim", str(len(vec)))],
    )
    db.execute(
        "INSERT INTO nodes VALUES ('n1', 1, 'fact', 'Deploy window',"
        " 'Deploys happen on Friday', 'en', '{}', 1000000, NULL)"
    )
    db.execute("INSERT INTO vectors VALUES ('n1', ?, ?)", (len(vec), vec.tobytes()))
    db.execute(
        "INSERT INTO nodes_fts VALUES ('n1',"
        " 'deploy window deploy window deploys happen on friday')"
    )
    db.commit()
    db.close()
    return settings


def version_of(path: Path) -> str:
    db = sqlite3.connect(path)
    try:
        return db.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0]
    finally:
        db.close()


def start(settings: Settings) -> daemon.Engine:
    eng = daemon.Engine(settings)
    assert eng.ready.wait(30)
    return eng


def test_old_memory_file_is_copied_then_upgraded_and_keeps_its_content(tmp_path):
    settings = old_home(tmp_path)
    eng = start(settings)
    assert eng.error is None
    assert "Friday" in eng.call("s", "ltm_search", {"query": "deploy window"})
    eng.close()
    copy = tmp_path / "memory.schema1.bak.sqlite3"
    assert version_of(settings.db_path) == "2" and version_of(copy) == "1"
    db = sqlite3.connect(copy)
    assert db.execute("SELECT text FROM nodes").fetchall() == [("Deploys happen on Friday",)]
    db.close()

    before = copy.read_bytes()  # a later start neither copies again nor touches the copy
    start(settings).close()
    assert copy.read_bytes() == before
    assert sorted(p.name for p in tmp_path.glob("*.bak*")) == [copy.name]


def test_no_copy_means_no_upgrade(tmp_path, monkeypatch):
    settings = old_home(tmp_path)

    def full(*a, **k):
        raise OSError("no space left on device")

    monkeypatch.setattr(daemon.os, "replace", full)
    eng = start(settings)
    assert eng.error is not None and "no space left" in eng.error
    eng.close()
    assert version_of(settings.db_path) == "1"


def test_new_memory_file_gets_no_copy(tmp_path):
    start(Settings(home=tmp_path, embedder="hashing")).close()
    assert not list(tmp_path.glob("*.bak*"))


def test_first_start_downloads_the_default_model_once(tmp_path, monkeypatch):
    hub = pytest.importorskip("huggingface_hub")
    from archive.embed import gemma

    monkeypatch.setenv("ARCHIVE_MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.delenv("ARCHIVE_MODEL_GEMMA_DIR", raising=False)
    calls = []

    def fake(repo, revision, allow_patterns):
        calls.append(repo)
        snap = tmp_path / "hub" / ("models--" + repo.replace("/", "--")) / "snapshots" / revision
        for f in allow_patterns:
            (snap / f).parent.mkdir(parents=True, exist_ok=True)
            (snap / f).write_bytes(b"x")

    monkeypatch.setattr(hub, "snapshot_download", fake)
    daemon.fetch_model("hashing")
    assert calls == []
    daemon.fetch_model("gemma")
    daemon.fetch_model("gemma")
    assert calls == [gemma.REPO]


def test_a_path_that_cannot_be_read_counts_as_absent():
    """systemd's ProtectHome=true makes ~/.cache unreadable: PermissionError from Path.is_dir().
    A name that is too long raises the same way and works for root and on every platform."""
    assert modelhome.has_files(Path("x" * 5000), ("config.json",)) is False
