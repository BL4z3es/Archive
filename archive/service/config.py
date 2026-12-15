"""Where the daemon keeps its files and how it is configured (ADR-0018).

Stdlib only: hooks import this module and must start fast (no numpy).

| Env | Default | Meaning |
|---|---|---|
| `ARCHIVE_HOME` | `~/.archive` | memory file, daemon.json, lock, log, sessions/ |
| `ARCHIVE_EMBEDDER` | `gemma` | embedder name for `get_embedder` (R7: fixed per memory file) |
| `ARCHIVE_PROFILE` | `small-8k` | `PROFILES` name or window size in tokens: Limbo budget |
| `ARCHIVE_LOG_TURNS` | `1` | `0` stops hooks from logging prompts and replies as episodes |
| `ARCHIVE_STOP_NUDGE` | `1` | `0` stops the end-of-turn memory check (Claude Code Stop hook) |
| `ARCHIVE_SESSION` | unset | session key; else `<host>:<project dir or cwd>` |
| `ARCHIVE_URL` | unset | client: use the hosted daemon at this URL; never start one |
| `ARCHIVE_TOKEN` | unset | client: token for `ARCHIVE_URL`; daemon: fixed token (hosted) |
| `ARCHIVE_PORT` | `0` (random) | daemon: fixed 127.0.0.1 port for a reverse proxy (hosted) |
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PROFILE = "small-8k"


def _flag(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() not in ("0", "false", "no", "off")


@dataclass(frozen=True, slots=True)
class Settings:
    home: Path
    embedder: str = "gemma"
    profile: str = DEFAULT_PROFILE
    log_turns: bool = True
    stop_nudge: bool = True
    url: str = ""
    token: str = ""
    port: int = 0

    @classmethod
    def from_env(cls, home: str | os.PathLike | None = None) -> Settings:
        root = home or os.environ.get("ARCHIVE_HOME") or Path.home() / ".archive"
        return cls(
            home=Path(root).expanduser(),
            embedder=os.environ.get("ARCHIVE_EMBEDDER", "").strip() or "gemma",
            profile=os.environ.get("ARCHIVE_PROFILE", "").strip() or DEFAULT_PROFILE,
            log_turns=_flag(os.environ.get("ARCHIVE_LOG_TURNS"), True),
            stop_nudge=_flag(os.environ.get("ARCHIVE_STOP_NUDGE"), True),
            url=os.environ.get("ARCHIVE_URL", "").strip().rstrip("/"),
            token=os.environ.get("ARCHIVE_TOKEN", "").strip(),
            port=int(os.environ.get("ARCHIVE_PORT", "").strip() or 0),
        )

    @property
    def remote(self) -> bool:
        """True when clients talk to a hosted daemon at `url` instead of a local one."""
        return bool(self.url)

    @property
    def db_path(self) -> Path:
        return self.home / "memory.sqlite3"

    @property
    def info_path(self) -> Path:
        return self.home / "daemon.json"

    @property
    def lock_path(self) -> Path:
        return self.home / "daemon.lock"

    @property
    def log_path(self) -> Path:
        return self.home / "daemon.log"

    @property
    def sessions_dir(self) -> Path:
        return self.home / "sessions"


def session_key(host: str, cwd: str | os.PathLike | None = None) -> str:
    """The session an agent conversation maps to. Hooks and the MCP connector of one
    project must agree, so: `ARCHIVE_SESSION` if set; for Claude Code the project
    root `CLAUDE_PROJECT_DIR` (set for hooks and plugin MCP servers); else `cwd`."""
    explicit = os.environ.get("ARCHIVE_SESSION", "").strip()
    if explicit:
        return explicit
    project = os.environ.get("CLAUDE_PROJECT_DIR", "").strip() if host == "claude-code" else ""
    where = project or (os.fspath(cwd) if cwd is not None else os.getcwd())
    return f"{host}:{os.path.realpath(where)}"


def build_id() -> int:
    """Newest modification time (ns) of the installed `archive` sources. A daemon
    started from older sources than its client is restarted (`ArchiveClient.ensure`)."""
    root = Path(__file__).resolve().parent.parent
    return max((p.stat().st_mtime_ns for p in root.rglob("*.py")), default=0)


def session_file(settings: Settings, key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return settings.sessions_dir / f"{digest}.json"
