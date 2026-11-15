"""SQLiteLTM: persistent long-term memory in one SQLite file.

Layout and behaviour: context/DATA_MODEL.md. Semantics match the reference
InMemoryLTM; tests/contract/test_ltm_contract.py runs against both.
Nothing is overwritten or deleted (R4): node updates add versions, edges
are closed, episodes and access events are append-only.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np

from archive.casefold import fold, tokens
from archive.contracts import (
    AccessEvent,
    AccessReason,
    Clock,
    Edge,
    Episode,
    Node,
    NodeKind,
    ScoredId,
    Vector,
    utcnow,
)
from archive.errors import ConfigError, DuplicateId, EmbedderMismatch, NotFound
from archive.ltm.memory_store import DIRECTIONS, check_vector, check_weight

SCHEMA_VERSION = 1
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS nodes (
  id TEXT NOT NULL, version INTEGER NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL,
  text TEXT NOT NULL DEFAULT '', lang TEXT NOT NULL DEFAULT 'und',
  attrs TEXT NOT NULL DEFAULT '{}', valid_from INTEGER NOT NULL, valid_to INTEGER,
  PRIMARY KEY (id, version));
CREATE UNIQUE INDEX IF NOT EXISTS nodes_current ON nodes(id) WHERE valid_to IS NULL;
CREATE INDEX IF NOT EXISTS nodes_kind ON nodes(kind) WHERE valid_to IS NULL;
CREATE TABLE IF NOT EXISTS vectors (node_id TEXT PRIMARY KEY, dim INTEGER NOT NULL,
  vec BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS edges (
  id TEXT PRIMARY KEY, src TEXT NOT NULL, dst TEXT NOT NULL, relation TEXT NOT NULL,
  weight REAL NOT NULL CHECK (weight > 0 AND weight <= 1), attrs TEXT NOT NULL DEFAULT '{}',
  valid_from INTEGER NOT NULL, valid_to INTEGER);
CREATE INDEX IF NOT EXISTS edges_src ON edges(src) WHERE valid_to IS NULL;
CREATE INDEX IF NOT EXISTS edges_dst ON edges(dst) WHERE valid_to IS NULL;
CREATE TABLE IF NOT EXISTS episodes (
  id TEXT PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, task_id TEXT,
  occurred_at INTEGER NOT NULL, mentions TEXT NOT NULL DEFAULT '[]',
  attrs TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS episodes_time ON episodes(occurred_at, id);
CREATE INDEX IF NOT EXISTS episodes_task ON episodes(task_id, occurred_at);
CREATE TABLE IF NOT EXISTS access_log (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, node_id TEXT NOT NULL, at INTEGER NOT NULL,
  reason TEXT NOT NULL, task_id TEXT);
CREATE INDEX IF NOT EXISTS access_node ON access_log(node_id, seq);
CREATE VIRTUAL TABLE IF NOT EXISTS nodes_fts USING fts5(
  id UNINDEXED, body, tokenize = 'unicode61 remove_diacritics 0');
CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts USING fts5(
  id UNINDEXED, body, tokenize = 'unicode61 remove_diacritics 0');
"""

_NODE_COLS = "id, version, kind, label, text, lang, attrs, valid_from, valid_to"
_EDGE_COLS = "id, src, dst, relation, weight, attrs, valid_from, valid_to"
_EP_COLS = "id, role, content, task_id, occurred_at, mentions, attrs"


def to_us(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    delta = dt.astimezone(UTC) - _EPOCH
    return (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds


def from_us(us: int | None) -> datetime | None:
    return None if us is None else _EPOCH + timedelta(microseconds=us)


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _fts_query(text: str) -> str | None:
    toks = sorted(set(tokens(text)))
    if not toks:
        return None
    return " OR ".join('"' + t.replace('"', '""') + '"' for t in toks)


def _node_body(label: str, text: str) -> str:
    return fold(f"{label} {label} {text}")


class SQLiteLTM:
    def __init__(
        self, path: str | os.PathLike[str], embedder_id: str, clock: Clock = utcnow
    ) -> None:
        self._clock = clock
        self._db = sqlite3.connect(str(path), isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(SCHEMA)
        meta = dict(self._db.execute("SELECT key, value FROM meta").fetchall())
        version = int(meta.get("schema_version", SCHEMA_VERSION))
        if version > SCHEMA_VERSION:
            self._db.close()
            raise ConfigError(f"schema_version {version} is newer than {SCHEMA_VERSION}")
        stored = meta.get("embedder_id")
        if stored is not None and stored != embedder_id:
            self._db.close()
            raise EmbedderMismatch(f"file was written with {stored!r}, not {embedder_id!r}")
        with self._tx():
            self._db.execute(
                "INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),)
            )
            self._db.execute("INSERT OR IGNORE INTO meta VALUES ('embedder_id', ?)", (embedder_id,))
        self.embedder_id = embedder_id
        dim = meta.get("dim")
        self._dim: int | None = None if dim is None else int(dim)
        self._matrix: tuple[list[str], np.ndarray] | None = None

    # ------------------------------------------------------------ plumbing
    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield self._db
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def _now(self) -> int:
        return to_us(self._clock())

    def _exists(self, node_id: str) -> bool:
        row = self._db.execute(
            "SELECT 1 FROM nodes WHERE id = ? AND valid_to IS NULL", (node_id,)
        ).fetchone()
        return row is not None

    @staticmethod
    def _node(row: tuple) -> Node:
        nid, version, kind, label, text, lang, attrs, vf, vt = row
        return Node(
            nid, NodeKind(kind), label, text, lang, json.loads(attrs), version,
            from_us(vf), from_us(vt),
        )  # fmt: skip

    @staticmethod
    def _edge(row: tuple) -> Edge:
        eid, src, dst, rel, w, attrs, vf, vt = row
        return Edge(eid, src, dst, rel, w, json.loads(attrs), from_us(vf), from_us(vt))

    @staticmethod
    def _episode(row: tuple) -> Episode:
        eid, role, content, task_id, at, mentions, attrs = row
        return Episode(
            eid, role, content, task_id, from_us(at), tuple(json.loads(mentions)),
            json.loads(attrs),
        )  # fmt: skip

    def _put_vector(self, node_id: str, v: np.ndarray) -> None:
        if self._dim is None:
            self._dim = int(v.shape[0])
            self._db.execute("INSERT OR REPLACE INTO meta VALUES ('dim', ?)", (str(self._dim),))
        self._db.execute(
            "INSERT OR REPLACE INTO vectors VALUES (?, ?, ?)",
            (node_id, int(v.shape[0]), v.astype("<f4").tobytes()),
        )
        self._matrix = None

    # ---------------------------------------------------------------- nodes
    def add_node(self, node: Node, vector: Vector | None = None) -> Node:
        v = None if vector is None else check_vector(vector, self._dim)
        now = self._now()
        with self._tx() as db:
            if db.execute("SELECT 1 FROM nodes WHERE id = ?", (node.id,)).fetchone():
                raise DuplicateId(node.id)
            db.execute(
                f"INSERT INTO nodes ({_NODE_COLS}) VALUES (?, 1, ?, ?, ?, ?, ?, ?, NULL)",
                (node.id, NodeKind(node.kind).value, node.label, node.text, node.lang,
                 _json(node.attrs), now),
            )  # fmt: skip
            db.execute(
                "INSERT INTO nodes_fts (id, body) VALUES (?, ?)",
                (node.id, _node_body(node.label, node.text)),
            )
            if v is not None:
                self._put_vector(node.id, v)
        return self.get_node(node.id)

    def get_node(self, node_id: str, as_of: datetime | None = None) -> Node | None:
        if as_of is None:
            row = self._db.execute(
                f"SELECT {_NODE_COLS} FROM nodes WHERE id = ? AND valid_to IS NULL", (node_id,)
            ).fetchone()
        else:
            t = to_us(as_of)
            row = self._db.execute(
                f"SELECT {_NODE_COLS} FROM nodes WHERE id = ? AND valid_from <= ? "
                "AND (valid_to IS NULL OR ? < valid_to) ORDER BY version DESC LIMIT 1",
                (node_id, t, t),
            ).fetchone()
        return None if row is None else self._node(row)

    def get_nodes(self, node_ids: Iterable[str]) -> list[Node]:
        ids = list(node_ids)
        if not ids:
            return []
        found: dict[str, Node] = {}
        for i in range(0, len(ids), 500):
            chunk = ids[i : i + 500]
            marks = ",".join("?" * len(chunk))
            for row in self._db.execute(
                f"SELECT {_NODE_COLS} FROM nodes WHERE valid_to IS NULL AND id IN ({marks})",
                chunk,
            ):
                found[row[0]] = self._node(row)
        return [found[i] for i in ids if i in found]

    def update_node(
        self,
        node_id: str,
        *,
        label: str | None = None,
        text: str | None = None,
        attrs: dict[str, Any] | None = None,
        vector: Vector | None = None,
    ) -> Node:
        v = None if vector is None else check_vector(vector, self._dim)
        now = self._now()
        with self._tx() as db:
            cur = self.get_node(node_id)
            if cur is None:
                raise NotFound(node_id)
            new_label = cur.label if label is None else label
            new_text = cur.text if text is None else text
            new_attrs = cur.attrs if attrs is None else attrs
            db.execute(
                "UPDATE nodes SET valid_to = ? WHERE id = ? AND valid_to IS NULL", (now, node_id)
            )
            db.execute(
                f"INSERT INTO nodes ({_NODE_COLS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                (node_id, cur.version + 1, NodeKind(cur.kind).value, new_label, new_text,
                 cur.lang, _json(new_attrs), now),
            )  # fmt: skip
            db.execute("DELETE FROM nodes_fts WHERE id = ?", (node_id,))
            db.execute(
                "INSERT INTO nodes_fts (id, body) VALUES (?, ?)",
                (node_id, _node_body(new_label, new_text)),
            )
            if v is not None:
                self._put_vector(node_id, v)
        return self.get_node(node_id)

    def node_history(self, node_id: str) -> list[Node]:
        rows = self._db.execute(
            f"SELECT {_NODE_COLS} FROM nodes WHERE id = ? ORDER BY version", (node_id,)
        ).fetchall()
        return [self._node(r) for r in rows]

    def node_ids(self, kinds: Iterable[NodeKind] | None = None) -> list[str]:
        if kinds is None:
            rows = self._db.execute(
                "SELECT id FROM nodes WHERE valid_to IS NULL ORDER BY id"
            ).fetchall()
        else:
            ks = [NodeKind(k).value for k in kinds]
            if not ks:
                return []
            marks = ",".join("?" * len(ks))
            rows = self._db.execute(
                f"SELECT id FROM nodes WHERE valid_to IS NULL AND kind IN ({marks}) ORDER BY id",
                ks,
            ).fetchall()
        return [r[0] for r in rows]

    def count_nodes(self) -> int:
        return self._db.execute("SELECT count(*) FROM nodes WHERE valid_to IS NULL").fetchone()[0]

    # ---------------------------------------------------------------- edges
    def add_edge(self, edge: Edge) -> Edge:
        check_weight(edge.weight)
        now = self._now()
        with self._tx() as db:
            if db.execute("SELECT 1 FROM edges WHERE id = ?", (edge.id,)).fetchone():
                raise DuplicateId(edge.id)
            for end in (edge.src, edge.dst):
                if not self._exists(end):
                    raise NotFound(end)
            db.execute(
                f"INSERT INTO edges ({_EDGE_COLS}) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                (edge.id, edge.src, edge.dst, edge.relation, float(edge.weight),
                 _json(edge.attrs), now),
            )  # fmt: skip
        row = self._db.execute(f"SELECT {_EDGE_COLS} FROM edges WHERE id = ?", (edge.id,))
        return self._edge(row.fetchone())

    def close_edge(self, edge_id: str) -> None:
        now = self._now()
        with self._tx() as db:
            if not db.execute("SELECT 1 FROM edges WHERE id = ?", (edge_id,)).fetchone():
                raise NotFound(edge_id)
            db.execute(
                "UPDATE edges SET valid_to = ? WHERE id = ? AND valid_to IS NULL", (now, edge_id)
            )

    def _edges_dir(self, column: str, node_id: str) -> list[tuple]:
        # one indexed lookup per direction; "src = ? OR dst = ?" defeats the partial indexes
        return self._db.execute(
            f"SELECT {_EDGE_COLS} FROM edges WHERE {column} = ? AND valid_to IS NULL",
            (node_id,),
        ).fetchall()

    def edges_of(self, node_id: str, direction: str = "both") -> list[Edge]:
        if direction not in DIRECTIONS:
            raise ValueError(f"direction must be one of {DIRECTIONS}")
        rows: dict[str, tuple] = {}
        if direction in ("out", "both"):
            rows.update((r[0], r) for r in self._edges_dir("src", node_id))
        if direction in ("in", "both"):
            rows.update((r[0], r) for r in self._edges_dir("dst", node_id))
        return [self._edge(rows[i]) for i in sorted(rows)]

    def degree(self, node_id: str) -> int:
        return len(self.edges_of(node_id, "both"))

    # ------------------------------------------------------ vectors, search
    def get_vector(self, node_id: str) -> Vector | None:
        row = self._db.execute("SELECT vec FROM vectors WHERE node_id = ?", (node_id,)).fetchone()
        return None if row is None else np.frombuffer(row[0], dtype="<f4").astype(np.float32)

    def _vectors(self) -> tuple[list[str], np.ndarray]:
        if self._matrix is None:
            rows = self._db.execute(
                "SELECT v.node_id, v.vec FROM vectors v JOIN nodes n "
                "ON n.id = v.node_id AND n.valid_to IS NULL ORDER BY v.node_id"
            ).fetchall()
            ids = [r[0] for r in rows]
            mat = (
                np.stack([np.frombuffer(r[1], dtype="<f4") for r in rows]).astype(np.float32)
                if rows
                else np.zeros((0, self._dim or 0), dtype=np.float32)
            )
            self._matrix = (ids, mat)
        return self._matrix

    def knn(
        self,
        vector: Vector,
        k: int,
        kinds: Iterable[NodeKind] | None = None,
        exclude: Iterable[str] = (),
    ) -> list[ScoredId]:
        ids, mat = self._vectors()
        if k <= 0 or not ids:
            return []
        q = check_vector(vector, self._dim)
        scores = mat @ q
        allowed = None if kinds is None else set(self.node_ids(kinds))
        skip = set(exclude)
        hits = [
            ScoredId(i, float(s))
            for i, s in zip(ids, scores, strict=True)
            if i not in skip and (allowed is None or i in allowed)
        ]
        hits.sort(key=lambda h: (-h.score, h.id))
        return hits[:k]

    def _fts(self, table: str, query: str, k: int) -> list[ScoredId]:
        q = _fts_query(query)
        if k <= 0 or q is None:
            return []
        rows = self._db.execute(
            f"SELECT id, -bm25({table}) FROM {table} WHERE {table} MATCH ?", (q,)
        ).fetchall()
        hits = [ScoredId(i, float(s)) for i, s in rows if s > 0]
        hits.sort(key=lambda h: (-h.score, h.id))
        return hits

    def text_search(
        self, query: str, k: int, kinds: Iterable[NodeKind] | None = None
    ) -> list[ScoredId]:
        hits = self._fts("nodes_fts", query, k)
        if kinds is not None:
            allowed = set(self.node_ids(kinds))
            hits = [h for h in hits if h.id in allowed]
        return hits[: max(k, 0)]

    # ---------------------------------------------------- episodes, access
    def add_episode(self, episode: Episode) -> Episode:
        at = to_us(episode.occurred_at) if episode.occurred_at else self._now()
        with self._tx() as db:
            if db.execute("SELECT 1 FROM episodes WHERE id = ?", (episode.id,)).fetchone():
                raise DuplicateId(episode.id)
            db.execute(
                f"INSERT INTO episodes ({_EP_COLS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (episode.id, episode.role, episode.content, episode.task_id, at,
                 _json(list(episode.mentions)), _json(episode.attrs)),
            )  # fmt: skip
            db.execute(
                "INSERT INTO episodes_fts (id, body) VALUES (?, ?)",
                (episode.id, fold(episode.content)),
            )
        return self.get_episode(episode.id)

    def episodes(
        self,
        task_id: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int | None = None,
    ) -> list[Episode]:
        if limit is not None and limit <= 0:
            return []
        where, params = [], []
        if task_id is not None:
            where.append("task_id = ?")
            params.append(task_id)
        if since is not None:
            where.append("occurred_at >= ?")
            params.append(to_us(since))
        if until is not None:
            where.append("occurred_at < ?")
            params.append(to_us(until))
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        sql = f"SELECT {_EP_COLS} FROM episodes {clause} ORDER BY occurred_at DESC, id DESC"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        rows = self._db.execute(sql, params).fetchall()
        return [self._episode(r) for r in reversed(rows)]

    def get_episode(self, episode_id: str) -> Episode | None:
        row = self._db.execute(
            f"SELECT {_EP_COLS} FROM episodes WHERE id = ?", (episode_id,)
        ).fetchone()
        return None if row is None else self._episode(row)

    def episode_search(self, query: str, k: int) -> list[ScoredId]:
        return self._fts("episodes_fts", query, k)[: max(k, 0)]

    def log_access(
        self, node_ids: Iterable[str], reason: AccessReason, task_id: str | None = None
    ) -> None:
        ids = list(node_ids)
        reason = AccessReason(reason)
        now = self._now()
        with self._tx() as db:
            for i in ids:
                if not db.execute("SELECT 1 FROM nodes WHERE id = ?", (i,)).fetchone():
                    raise NotFound(i)
            db.executemany(
                "INSERT INTO access_log (node_id, at, reason, task_id) VALUES (?, ?, ?, ?)",
                [(i, now, reason.value, task_id) for i in ids],
            )

    def access_history(self, node_id: str) -> list[AccessEvent]:
        rows = self._db.execute(
            "SELECT node_id, at, reason, task_id FROM access_log WHERE node_id = ? ORDER BY seq",
            (node_id,),
        ).fetchall()
        return [AccessEvent(n, from_us(at), AccessReason(r), t) for n, at, r, t in rows]

    def close(self) -> None:
        self._db.close()
