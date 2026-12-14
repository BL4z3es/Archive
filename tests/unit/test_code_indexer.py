"""Code memos: Python indexer and agent memos (ADR-0018, T-126)."""

import pytest

from archive.code import code_id, index_path, write_memo
from archive.embed import get_embedder
from archive.ltm import InMemoryLTM

SRC = '''"""Rover helpers.

More detail here.
"""
import os


def calibrate(offset: float = 0.0) -> float:
    """Calibrate the lidar."""
    os.environ.get("X")
    return helper(offset)


def helper(x):
    return x


class Rover:
    """A rover."""

    def drive(self, speed):
        return self.stop() + helper(speed)

    def stop(self):
        return 0
'''


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "rover"
    (root / ".git").mkdir(parents=True)
    (root / "pkg").mkdir()
    (root / "pkg" / "core.py").write_text(SRC, encoding="utf-8")
    (root / "pkg" / "get.py").write_text("def get():\n    return 1\n", encoding="utf-8")
    (root / "env" / "lib").mkdir(parents=True)
    (root / "env" / "lib" / "skip.py").write_text("def skipped():\n    pass\n")
    (root / "evals" / "data").mkdir(parents=True)
    (root / "evals" / "data" / "x.py").write_text("def data():\n    pass\n")
    (root / "bad.py").write_text("def broken(:\n", encoding="utf-8")
    return root


@pytest.fixture
def store(clock):
    return InMemoryLTM(get_embedder("hashing").embedder_id, clock)


def _out(store, nid):
    return {(e.relation, e.dst) for e in store.edges_of(nid, "out")}


def test_index_nodes_and_edges(repo, store):
    emb = get_embedder("hashing")
    rep = index_path(store, emb, repo)
    assert rep.repo == "rover" and rep.files == 2 and rep.errors == ["bad.py"]
    ids = set(store.node_ids())
    cid = lambda q: code_id("rover", "pkg/core.py", q)  # noqa: E731
    assert {code_id("rover", "pkg/core.py"), cid("calibrate"), cid("Rover.drive")} <= ids
    assert not any("skip" in i or "evals/data" in i for i in ids)
    node = store.get_node(cid("calibrate"))
    assert node.attrs["type"] == "function" and node.attrs["lineno"] == 8
    assert node.text.startswith("def calibrate(offset: float=0.0) -> float (in pkg/core.py)")
    assert "Doc: Calibrate the lidar." in node.text
    assert "return helper" not in node.text  # no file contents
    assert store.get_node(code_id("rover", "pkg/core.py")).text.endswith("Doc: Rover helpers.")
    assert ("calls", cid("helper")) in _out(store, cid("calibrate"))
    # os.environ.get() must not link to the unrelated get() in another file
    assert ("calls", code_id("rover", "pkg/get.py", "get")) not in _out(store, cid("calibrate"))
    drive = _out(store, cid("Rover.drive"))
    assert {
        ("method of", cid("Rover")),
        ("calls", cid("Rover.stop")),
        ("calls", cid("helper")),
    } <= drive


def test_reindex_is_incremental_and_keeps_memos(repo, store):
    emb = get_embedder("hashing")
    index_path(store, emb, repo)
    nid = code_id("rover", "pkg/core.py", "helper")
    write_memo(store, emb, repo / "pkg" / "core.py", "helper", "Identity; kept for the API.")
    assert store.get_node(nid).attrs["memo_stale"] is False
    again = index_path(store, emb, repo)
    assert (again.added, again.revised, again.edges) == (0, 0, 0)

    src = SRC.replace("def helper(x):\n    return x", "def helper(x):\n    return x * 2")
    src = src.replace("    def stop(self):\n        return 0\n", "")
    (repo / "pkg" / "core.py").write_text(src, encoding="utf-8")
    rep = index_path(store, emb, repo / "pkg")
    node = store.get_node(nid)
    assert node.attrs["memo"] == "Identity; kept for the API." and node.attrs["memo_stale"] is True
    assert "Memo: Identity" in node.text
    assert len(store.node_history(nid)) == 3  # indexed, memo, code change
    stop = store.get_node(code_id("rover", "pkg/core.py", "Rover.stop"))
    assert stop.attrs["removed"] is True and rep.removed == 1
    assert store.get_node(code_id("rover", "bad.py")) is None


def test_memo_for_other_languages(repo, store):
    emb = get_embedder("hashing")
    (repo / "web").mkdir()
    (repo / "web" / "app.ts").write_text("export function boot() {}\n")
    node = write_memo(store, emb, repo / "web" / "app.ts", "boot", "Starts the web UI.")
    assert node.id == code_id("rover", "web/app.ts", "boot")
    assert node.attrs["language"] == "ts" and "Memo: Starts the web UI." in node.text
    again = write_memo(store, emb, repo / "web" / "app.ts", "boot", "Starts the UI; idempotent.")
    assert again.version == 2


def test_missing_path(store):
    with pytest.raises(FileNotFoundError):
        index_path(store, get_embedder("hashing"), "/no/such/path")
