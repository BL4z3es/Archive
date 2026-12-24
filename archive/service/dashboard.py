"""What Remote Manager shows about this service: state, size, contents (ADR-0028).

`GET /rm/widgets` returns a widget document (BL4z3es/RM, docs/apps.md) and `GET /rm/health`
says whether the service can answer. Numbers and client names only: no label, text or `user`
of the memory is ever in them.

The memory files are read through read-only connections of their own, on the HTTP thread, so
a dashboard that refreshes never waits for the worker thread and never delays it.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from archive.service.clients import COMMON, OWNER_NAME, ClientFile
from archive.service.config import Settings

DAYS = 14
REFRESH_SECONDS = 30
KINDS = {"fact": "Facts", "entity": "Entities", "skill": "Skills", "concept": "Concepts"}
_DAY_US = 86_400_000_000

_NODES = "SELECT kind, COUNT(*) FROM nodes WHERE valid_to IS NULL GROUP BY kind"
_VERSIONS = "SELECT COUNT(*) FROM nodes"
_LINKS = "SELECT COUNT(*) FROM edges WHERE valid_to IS NULL"
_READS = "SELECT COUNT(*) FROM access_log WHERE at >= ?"
_WRITTEN = "SELECT valid_from / ?, COUNT(*) FROM nodes WHERE valid_from >= ? GROUP BY 1"
_LAST = "SELECT MAX(valid_from) FROM nodes"
# COALESCE order: who wrote this version, else who created the node (ADR-0026).
_WRITERS = """
SELECT COALESCE(json_extract(attrs, '$.changed_by'), json_extract(attrs, '$.written_by'), ''),
       COUNT(*), MAX(valid_from)
FROM nodes GROUP BY 1"""
_CHATS = "SELECT COUNT(*) FROM aio_sessions"
_FILES = "SELECT COUNT(*) FROM files"


def asked_by_rm(headers: Any) -> bool:
    """Whether Remote Manager asks, on this machine. It names the app in a header that a page
    of another site cannot send; a request through the public proxy has X-Forwarded-For."""
    return bool(headers.get("X-RM-App")) and not headers.get("X-Forwarded-For")


def human(size: float) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.2f} GB"


def _tree_size(root: Path) -> int:
    """Bytes below `root`. Links are not followed: the model cache links to its own blobs."""
    total = 0
    for folder, _, names in os.walk(root):
        for name in names:
            try:
                total += os.lstat(os.path.join(folder, name)).st_size
            except OSError:  # a write-ahead file that went away
                continue
    return total


def _db_size(path: Path) -> int:
    """A memory file with its write-ahead log."""
    total = 0
    for name in (path.name, path.name + "-wal"):
        try:
            total += path.with_name(name).stat().st_size
        except OSError:
            continue
    return total


def _open(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=2)
    con.execute("PRAGMA query_only = ON")
    return con


def _count(con: sqlite3.Connection, sql: str) -> int:
    """0 if the table is not there: files and conversations are made on first use."""
    try:
        return con.execute(sql).fetchone()[0]
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            return 0
        raise


def _resident() -> int | None:
    """Memory of this process in bytes (Linux)."""
    try:
        for line in Path("/proc/self/status").read_text(encoding="ascii").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def _ago(us: int | None, now: datetime) -> str:
    if us is None:
        return "never"
    minutes = int((now - datetime.fromtimestamp(us / 1e6, UTC)).total_seconds() // 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // 1440} days ago"


def _memory(settings: Settings, now: datetime) -> dict[str, Any]:
    since = int(now.timestamp() * 1e6)
    first_day = since // _DAY_US - DAYS + 1
    with closing(_open(settings.db_path)) as con:
        return {
            "kinds": dict(con.execute(_NODES).fetchall()),
            "versions": con.execute(_VERSIONS).fetchone()[0],
            "links": con.execute(_LINKS).fetchone()[0],
            "reads": con.execute(_READS, (since - _DAY_US,)).fetchone()[0],
            "days": dict(con.execute(_WRITTEN, (_DAY_US, first_day * _DAY_US)).fetchall()),
            "first_day": first_day,
            "last": con.execute(_LAST).fetchone()[0],
            "writers": {name: (n, at) for name, n, at in con.execute(_WRITERS)},
        }


def _talks(settings: Settings) -> tuple[int, int]:
    path = settings.home / "conversations.sqlite3"
    if not path.exists():
        return 0, 0
    with closing(_open(path)) as con:
        return _count(con, _CHATS), _count(con, _FILES)


def _rights(row: dict[str, Any] | None) -> str:
    if row is None:
        return "removed"
    facts = [word for word in ("read", "write") if row.get(word) is True]
    users = row.get("users")
    chats = "all chats" if users == "*" else "some chats" if users else ""
    if users == [COMMON]:
        chats = "common chats"
    return ", ".join([*facts, *([chats] if chats else [])]) or "none"


def _clients(settings: Settings, writers: dict[str, tuple[int, int]], now: datetime) -> dict:
    try:
        rows = ClientFile(settings.clients_path).rows()
    except (OSError, ValueError, KeyError, TypeError):
        rows = {}
    names = sorted({*rows, *(name for name in writers if name)} - {OWNER_NAME})
    table = []
    for name in [OWNER_NAME, *names]:
        count, at = writers.get(name, (0, None))
        rights = "everything" if name == OWNER_NAME else _rights(rows.get(name))
        table.append([name, rights, count, _ago(at, now) if count else "never"])
    if "" in writers:
        table.append(["not recorded", "", writers[""][0], _ago(writers[""][1], now)])
    return {
        "type": "table",
        "title": "Clients",
        "columns": ["Client", "Rights", "Writes", "Last write"],
        "rows": table,
    }


def _state(error: str | None, ready: bool) -> tuple[str, str]:
    if error is not None:
        return "bad", f"Could not start: {error}"
    return ("ok", "Running") if ready else ("warn", "Loading the model")


def health(*, ready: bool, error: str | None) -> tuple[int, dict[str, Any]]:
    state, text = _state(error, ready)
    return (503 if state == "bad" else 200), {"state": state, "text": text}


def widgets(
    settings: Settings,
    *,
    ready: bool,
    error: str | None,
    version: str,
    embedder: str | None,
    sessions: int,
    started: datetime,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    state, text = _state(error, ready)
    out: list[dict[str, Any]] = [
        {"type": "status", "label": "Archive", "state": state, "text": f"{text}, {version}"}
    ]
    try:
        memory = _memory(settings, now)
        chats, files = _talks(settings)
    except sqlite3.Error as exc:
        # A new service has no memory file until its model has loaded.
        note = "There is no memory file yet." if not ready else f"Cannot read the memory: {exc}"
        out.append({"type": "text", "text": note})
    else:
        out += _contents(memory, chats, files, now)
        out.append(_clients(settings, memory["writers"], now))
    out.append(_sizes(settings))
    out.append(_disk(settings.home))
    out.append({
        "type": "table",
        "title": "Service",
        "columns": ["", ""],
        "rows": [
            ["Version", version],
            ["Model", embedder or "loading"],
            ["Running since", started.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")],
            ["Open sessions", sessions],
            ["Files it reads", settings.files],
        ],
    })  # fmt: skip
    return {"title": "Archive", "refresh_seconds": REFRESH_SECONDS, "widgets": out}


def _contents(memory: dict[str, Any], chats: int, files: int, now: datetime) -> list[dict]:
    kinds = memory["kinds"]
    names = sorted(kinds, key=lambda kind: (-kinds[kind], kind))
    days = range(memory["first_day"], memory["first_day"] + DAYS)
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    return [
        {
            "type": "stats",
            "title": "Memory",
            "items": [
                {"label": "Nodes", "value": sum(kinds.values()),
                 "note": f"{memory['versions']} versions"},
                {"label": "Links", "value": memory["links"]},
                {"label": "Conversations", "value": chats},
                {"label": "Files", "value": files},
                {"label": "Reads in 24 h", "value": memory["reads"]},
                {"label": "Last write", "value": _ago(memory["last"], now)},
            ],
        },
        {
            "type": "chart",
            "kind": "bar",
            "title": f"Writes per day, last {DAYS} days",
            "labels": [(epoch + timedelta(days=day)).strftime("%d %b") for day in days],
            "series": [{"name": "Writes", "points": [memory["days"].get(day, 0) for day in days]}],
        },
        {
            "type": "table",
            "title": "Kinds of nodes",
            "columns": ["Kind", "Nodes"],
            "rows": [[KINDS.get(kind, kind.capitalize()), kinds[kind]] for kind in names],
        },
    ]  # fmt: skip


def _sizes(settings: Settings) -> dict[str, Any]:
    home = settings.home
    graph, talks = _db_size(settings.db_path), _db_size(home / "conversations.sqlite3")
    model, total = _tree_size(home / "hf"), _tree_size(home)
    resident = _resident()
    items = [
        {"label": "Everything on disk", "value": human(total)},
        {"label": "Knowledge graph", "value": human(graph)},
        {"label": "Conversations and files", "value": human(talks)},
        {"label": "Model", "value": human(model)},
    ]
    if resident is not None:
        items.append({"label": "Memory in use", "value": human(resident)})
    return {"type": "stats", "title": "Size", "items": items}


def _disk(home: Path) -> dict[str, Any]:
    disk = shutil.disk_usage(home)
    return {
        "type": "meter",
        "label": "Disk of the server",
        "value": round(100 * disk.used / disk.total, 1),
        "note": f"{human(disk.free)} free of {human(disk.total)}",
    }
