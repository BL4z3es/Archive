"""Where the service keeps its files and how it is configured (ADR-0018, ADR-0019).

Stdlib only. The tokens of other clients are in `clients.json` (`clients`, ADR-0026).

| Env | Default | Meaning |
|---|---|---|
| `ARCHIVE_HOME` | `~/.archive` | memory files, clients.json, daemon.json, lock, log, sessions/ |
| `ARCHIVE_EMBEDDER` | `gemma` | embedder name for `get_embedder` (R7: fixed per memory file) |
| `ARCHIVE_PROFILE` | `small-8k` | `PROFILES` name or window size in tokens: Limbo budget |
| `ARCHIVE_FILES` | `text` | what `file_add` reads: `off`, or some of `text,ocr,audio,photo,music` |
| `ARCHIVE_TOKEN` | unset (random) | token of the client `owner` (all rights; hosted: fixed) |
| `ARCHIVE_PORT` | `0` (random) | fixed 127.0.0.1 port for the reverse proxy (hosted) |
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PROFILE = "small-8k"


@dataclass(frozen=True, slots=True)
class Settings:
    home: Path
    embedder: str = "gemma"
    profile: str = DEFAULT_PROFILE
    token: str = ""
    port: int = 0
    files: str = "text"

    @classmethod
    def from_env(cls, home: str | os.PathLike | None = None) -> Settings:
        root = home or os.environ.get("ARCHIVE_HOME") or Path.home() / ".archive"
        return cls(
            home=Path(root).expanduser(),
            embedder=os.environ.get("ARCHIVE_EMBEDDER", "").strip() or "gemma",
            profile=os.environ.get("ARCHIVE_PROFILE", "").strip() or DEFAULT_PROFILE,
            token=os.environ.get("ARCHIVE_TOKEN", "").strip(),
            port=int(os.environ.get("ARCHIVE_PORT", "").strip() or 0),
            files=os.environ.get("ARCHIVE_FILES", "").strip() or "text",
        )

    @property
    def db_path(self) -> Path:
        return self.home / "memory.sqlite3"

    @property
    def clients_path(self) -> Path:
        return self.home / "clients.json"

    @property
    def info_path(self) -> Path:
        return self.home / "daemon.json"

    @property
    def lock_path(self) -> Path:
        return self.home / "daemon.lock"

    @property
    def sessions_dir(self) -> Path:
        return self.home / "sessions"


def build_id() -> int:
    """Newest modification time (ns) of the installed `archive` sources (in /v1/health)."""
    root = Path(__file__).resolve().parent.parent
    return max((p.stat().st_mtime_ns for p in root.rglob("*.py")), default=0)


def session_file(settings: Settings, key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return settings.sessions_dir / f"{digest}.json"
