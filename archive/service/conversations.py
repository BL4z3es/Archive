"""Conversations and files for the MCP service: `archive.vb5` behind six tools (ADR-0025).

They live in their own file, `ARCHIVE_HOME/conversations.sqlite3`, made on first use: the shared
graph (`memory.sqlite3`) and its search do not change. The model the service has loaded is shared.

| Tool | What it does |
|---|---|
| `chat_save` | save messages word for word, as a new session or added to one |
| `chat_recall` | the evidence for a question: messages and file text, within the token budget |
| `chat_read` | list sessions, read one, or read a message with its earlier texts |
| `chat_revise` | correct a message; the old text stays readable |
| `file_add`, `file_list` | remember a file a client sends; the files and their state |

Nothing here deletes (ADR-0024): `archive.vb5`'s `edit` erases the old words, so `chat_revise`
writes them back as history in the same transaction. Message ids are full ids, never `#3`: a short
reference would mean another node in `memory_revise`. Every method runs on the daemon's worker
thread; only the reading of files goes on in vb5's own background thread.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import shutil
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from archive.contracts import AccessReason, Clock, Embedder, Episode, utcnow
from archive.errors import ArchiveError, ConfigError, NotFound
from archive.service.agent_tools import _STR, _fn
from archive.service.config import Settings
from archive.service.redact import redact, redact_value
from archive.service.sessions import resolve_profile
from archive.vb3_aio import EMBEDDER_NAMES, ID_RE, SettingError
from archive.vb5 import Archive

MAX_TURNS = 200  # per call: embedding runs on the one worker thread
READ_TURNS = 60  # messages shown by one chat_read
NEIGHBOURS = 2  # messages shown before and after a message
LIST_MAX = 20  # sessions listed
WAIT_S = 2.0  # small files are read before file_add answers
LOCK_S = 120.0  # a background read may have to wait for a long chat_save
PROCESSORS = ("text", "ocr", "audio", "photo", "music")
# What the service switches on besides vb5's defaults for the embedder.
SWITCHES: dict[str, Any] = {"no_match": "flag", "date_search": "boost", "updates": "mark"}

_USER = {
    "type": "string",
    "description": "Keep and search a separate memory under this name (one per person of a bot). "
    "Leave out for the common one. A client may be limited to some names.",
}
_DATE = {"type": "string", "description": "YYYY-MM-DD or ISO time; default now (UTC)."}

CHAT_SPECS: list[dict] = [
    _fn(
        "chat_save",
        "Save messages of a conversation word for word, with who said them and when. Use it to "
        "remember a conversation; durable facts still go to memory_remember. Without session_id "
        "a new session starts; give the returned id to add to it on the same day.",
        {
            "turns": {
                "type": "array",
                "description": f"The messages in order, at most {MAX_TURNS}.",
                "items": {
                    "type": "object",
                    "properties": {"speaker": _STR, "text": _STR},
                    "required": ["speaker", "text"],
                },
            },
            "session_id": _STR,
            "date": _DATE,
            "user": _USER,
        },
        ["turns"],
    ),
    _fn(
        "chat_recall",
        "What saved conversations and files say about a question. Give the whole question, with "
        "names and times ('What did Ada say about the trip last week?'). It says so when the "
        "answer may be missing, and marks facts that a later message replaced.",
        {
            "question": _STR,
            "since": {"type": "string", "description": "Favour messages from this day on."},
            "until": {"type": "string", "description": "Favour messages up to this day."},
            "user": _USER,
        },
        ["question"],
    ),
    _fn(
        "chat_read",
        "Without id: the latest sessions. With a session id: its messages. With a message id: "
        "that message, its neighbours and its earlier texts.",
        {"id": _STR, "start": {"type": "integer", "minimum": 0, "default": 0}, "user": _USER},
        [],
    ),
    _fn(
        "chat_revise",
        "Correct a saved message (a typo, a misheard word). Searches then find the new text; the "
        "old one is kept as history.",
        {"id": {"type": "string", "description": "Message id."}, "text": _STR, "user": _USER},
        ["id", "text"],
    ),
    _fn(
        "file_add",
        "Remember a file: its text becomes searchable with chat_recall. Give text, or "
        "content_base64 for PDF and Word (at most about 3 MB). The original is not kept.",
        {
            "name": {"type": "string", "description": "File name with extension."},
            "text": _STR,
            "content_base64": _STR,
            "note": {"type": "string", "description": "What it is; helps to find it."},
            "date": _DATE,
            "session_id": {"type": "string", "description": "The conversation it belongs to."},
            "user": _USER,
        },
        ["name"],
    ),
    _fn("file_list", "The remembered files and what was read from each.", {"user": _USER}, []),
]
CHAT_TOOLS = frozenset(s["function"]["name"] for s in CHAT_SPECS)


class ConversationMemory(Archive):
    """vb5's memory as the service needs it: full message ids, secrets in files hidden."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        limbo = self.system.limbo
        limbo.config = replace(limbo.config, ids="full")

    def _file_text(self, text: str) -> str:
        return redact(text)[0]


def file_switches(spec: str) -> dict[str, Any]:
    """`ARCHIVE_FILES`: "off", or processors separated by commas."""
    names = [x for x in re.split(r"[\s,]+", spec.strip().lower()) if x]
    if names == ["off"]:
        return {"files": False}
    bad = sorted(set(names) - set(PROCESSORS))
    if bad or not names:
        raise ConfigError(f"ARCHIVE_FILES must be off or some of {', '.join(PROCESSORS)}: {spec!r}")
    return {"files": True, "files_keep": "none", **{f"files_{n}": True for n in names}}


def _disk_name(name: str, *, is_text: bool) -> str:
    """A name every file system takes, with an extension that says "text" for plain text."""
    from archive.files.base import TEXT_EXT

    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    base = re.sub(r'[<>:"|?*\x00-\x1f]', "_", base).strip(" .") or "file"
    stem, dot, ext = base.rpartition(".")
    base = f"{stem[:80]}.{ext}" if dot and len(ext) <= 10 else base[:80]
    if is_text and Path(base).suffix.lower() not in TEXT_EXT:
        base += ".txt"
    return base


class ConversationTools:
    """Like `AgentTools.call`: a string for every input, "error: ..." for bad ones."""

    def __init__(self, settings: Settings, embedder: Embedder, clock: Clock = utcnow) -> None:
        self.settings = settings
        self.embedder = embedder
        self.clock = clock
        self.path = settings.home / "conversations.sqlite3"
        self.incoming = settings.home / "incoming"  # files that are still being read
        self._mem: ConversationMemory | None = None

    # ----------------------------------------------------------------- open
    def memory(self) -> ConversationMemory:
        if self._mem is None:
            names = {v: k for k, v in EMBEDDER_NAMES.items()}
            name = names.get(self.settings.embedder)
            if name is None:
                raise ConfigError(
                    f"conversations need one of the embedders {sorted(names)}, "
                    f"not {self.settings.embedder!r}"
                )
            self.settings.home.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._mem = ConversationMemory.open(
                str(self.path),
                window=resolve_profile(self.settings.profile).context_window,
                config={"embedder": name, **SWITCHES, **file_switches(self.settings.files)},
                lock_timeout=LOCK_S,
                loaded_embedder=self.embedder,
            )
            self._resume_files()
        return self._mem

    def view(self, user: str | None) -> ConversationMemory:
        mem = self.memory()
        return mem.for_user(user) if user else mem

    def close(self) -> None:
        if self._mem is not None:
            self._mem.close()
            self._mem = None

    # ------------------------------------------------------------- dispatch
    def call(self, name: str, arguments: dict | str | None) -> str:
        try:
            args: Any = json.loads(arguments) if isinstance(arguments, str) else arguments
        except json.JSONDecodeError as exc:
            return f"error: arguments are not valid JSON ({exc.msg})"
        if args is None:
            args = {}
        if not isinstance(args, dict):
            return "error: arguments must be a JSON object"
        handler: Callable[..., str] | None = (
            getattr(self, f"_t_{name}") if name in CHAT_TOOLS else None
        )
        if handler is None:
            return f"error: unknown tool {name!r}"
        args = dict(args)
        raw = args.pop("content_base64", None)  # its text is cleaned after it is read
        args, hidden = redact_value(args)
        if raw is not None:
            args["content_base64"] = raw
        try:
            out = handler(**args)
        except TypeError as exc:
            return f"error: bad arguments for {name}: {exc}"
        except (ArchiveError, ValueError, OSError) as exc:
            return f"error: {type(exc).__name__}: {exc}"
        if hidden:
            out += (
                f"\n(note: {hidden} secret-like value(s) were replaced by [REDACTED] before saving)"
            )
        return out

    # -------------------------------------------------------- conversations
    def _t_chat_save(
        self,
        turns: list,
        session_id: str | None = None,
        date: str | None = None,
        user: str | None = None,
    ) -> str:
        if not isinstance(turns, list) or not turns:
            return "error: turns must be a list of {speaker, text}"
        if len(turns) > MAX_TURNS:
            return f"error: {len(turns)} messages; send at most {MAX_TURNS} per call"
        pairs = []
        for t in turns:
            if not isinstance(t, dict) or not isinstance(t.get("text"), str):
                return "error: each turn needs speaker and text"
            who = " ".join(str(t.get("speaker") or "").split())
            if not who:
                return "error: each turn needs speaker and text"
            pairs.append((who, t["text"]))
        mem = self.view(user)
        now = self.clock()
        when = str(date) if date else now.isoformat(timespec="seconds")
        datetime.fromisoformat(when)  # ValueError: said to the caller
        if session_id:
            sid = str(session_id)
            row = self._session(mem, sid)
            if row["date"][:10] != when[:10]:
                return (
                    f"error: session {sid} is of {row['date'][:10]}, these messages are of "
                    f"{when[:10]}: leave session_id out to start a new session"
                )
            ids = mem.add_turns(sid, pairs)
        else:
            sid = f"s{uuid.uuid4().hex[:12]}"
            ids = mem.add_session(when, pairs, sid=sid)
        if not ids:
            return "error: every message is empty"
        return f"ok: saved in session {sid} ({when[:10]}), messages {ids[0]} to {ids[-1]}"

    def _t_chat_recall(
        self,
        question: str,
        since: str | None = None,
        until: str | None = None,
        user: str | None = None,
    ) -> str:
        if not str(question).strip():
            return "error: question is empty"
        mem = self.view(user)
        if not mem.system.store.count_nodes() and not mem.files():
            whose = f" for user {user!r}" if user else ""
            return f"no conversations or files are saved{whose}"
        text = mem.recall(str(question), now=self.clock(), since=since or None, until=until or None)
        return text or "nothing found"

    @staticmethod
    def _session(mem: ConversationMemory, sid: str) -> dict[str, Any]:
        with mem._guard():
            row = mem._row(sid)
        if row is None:
            raise NotFound(f"session {sid!r} does not exist")
        return row

    def _message(self, mem: ConversationMemory, ref: str) -> tuple[dict[str, Any], int]:
        """(session row, position) of a message id; NotFound for anything else."""
        m = ID_RE.match(ref)
        if m is None:
            raise NotFound(f"{ref!r} is not a message id (they look like s1a2b3c4d5e6f:00003)")
        row = self._session(mem, m["sid"])
        if int(m["num"]) not in row["nums"]:
            raise NotFound(f"message {ref!r} does not exist")
        return row, row["nums"].index(int(m["num"]))

    def _t_chat_read(self, id: str | None = None, start: int = 0, user: str | None = None) -> str:
        mem = self.view(user)
        if not id:
            with mem._guard():
                rows = mem._all_rows()
            if not rows:
                return "no conversations are saved"
            rows.sort(key=lambda r: r["date"], reverse=True)
            lines = []
            for r in rows[:LIST_MAX]:
                who = ", ".join(dict.fromkeys(w for w, _ in r["turns"]))
                lines.append(f"{r['sid']} {r['date'][:10]}: {len(r['turns'])} messages, {who}")
            more = f"\n({len(rows) - LIST_MAX} older sessions)" if len(rows) > LIST_MAX else ""
            return "\n".join(lines) + more
        ref = str(id)
        if ID_RE.match(ref) is None:
            row = self._session(mem, ref)
            lo = max(0, int(start))
            hi = min(len(row["turns"]), lo + READ_TURNS)
            old: list[Episode] = []
        else:
            row, at = self._message(mem, ref)
            lo, hi = max(0, at - NEIGHBOURS), min(len(row["turns"]), at + NEIGHBOURS + 1)
            old = self._earlier(mem, f"{row['sid']}:{row['nums'][at]:05d}")
        out = [f"session {row['sid']}, {row['date'][:10]}"]
        ids = []
        for num, (who, text) in list(zip(row["nums"], row["turns"], strict=True))[lo:hi]:
            ids.append(f"{row['sid']}:{num:05d}")
            body = text.replace("\n", "\n    ")
            out.append(f"  {ids[-1]} {who}: {body}")
        if ids:
            mem.system.store.log_access(ids, AccessReason.READ)
        if hi < len(row["turns"]) and not old and ID_RE.match(ref) is None:
            out.append(f"({len(row['turns']) - hi} more: start={hi})")
        out += [f"  before {e.occurred_at:%Y-%m-%d %H:%M}: {e.content}" for e in old]
        return "\n".join(out)

    @staticmethod
    def _earlier(mem: ConversationMemory, turn_id: str) -> list[Episode]:
        """The texts a message had before it was corrected, oldest first."""
        eps = mem.system.store.episodes(task_id=turn_id)
        return sorted((e for e in eps if e.role == "correction"), key=lambda e: e.attrs["n"])

    def _t_chat_revise(self, id: str, text: str, user: str | None = None) -> str:
        text = str(text)
        if not text.strip():
            return "error: text is empty; a message can be corrected, not deleted"
        mem = self.view(user)
        with mem._guard():
            row, at = self._message(mem, str(id))
            turn_id = f"{row['sid']}:{row['nums'][at]:05d}"
            before = row["turns"][at][1]
            if before == text:
                return f"ok: {turn_id} already says that"
            history = self._earlier(mem, turn_id)
            history.append(
                Episode(
                    f"old{uuid.uuid4().hex[:16]}", "correction", before, turn_id, self.clock(),
                    attrs={"n": len(history)},
                )
            )  # fmt: skip
            with mem._tx():  # `edit` erases the old words and their history: both go back in
                mem.edit(turn_id, text)
                for ep in history:  # `mentions`: a user's `forget` of the message takes them too
                    mem.system.store.add_episode(replace(ep, mentions=(turn_id,)))
        return f"ok: {turn_id} corrected; the old text is kept (chat_read {turn_id})"

    # ---------------------------------------------------------------- files
    def _t_file_add(
        self,
        name: str,
        text: str | None = None,
        content_base64: str | None = None,
        note: str = "",
        date: str | None = None,
        session_id: str | None = None,
        user: str | None = None,
    ) -> str:
        if (text is None) == (content_base64 is None):
            return "error: give either text or content_base64"
        if text is not None:
            data = str(text).encode("utf-8")
        else:
            try:
                data = base64.b64decode("".join(str(content_base64).split()), validate=True)
            except (binascii.Error, ValueError):
                return "error: content_base64 is not valid base64"
        if not data.strip():
            return "error: the file is empty"
        mem = self.view(user)
        if not mem.settings()["files"]:
            raise SettingError("files are switched off on this server (ARCHIVE_FILES=off)")
        if session_id:
            self._session(mem, str(session_id))
        job = self.incoming / uuid.uuid4().hex
        job.mkdir(parents=True, mode=0o700)
        path = job / _disk_name(str(name), is_text=text is not None)
        try:
            path.write_bytes(data)
            fid = mem.add_file(
                path,
                sid=str(session_id) if session_id else None,
                date=str(date)
                if date
                else (None if session_id else self.clock().date().isoformat()),
                note=str(note),
                background=True,
            )
            (job / "job.json").write_text(
                json.dumps({"id": fid, "user": mem.user, "name": path.name}), encoding="utf-8"
            )
        except BaseException:
            shutil.rmtree(job, ignore_errors=True)
            raise
        self._watch(mem, fid, job)
        mem.wait_files(timeout=WAIT_S)
        return f"ok: {self._file_line(mem.file_status(fid))}"

    def _watch(self, mem: ConversationMemory, fid: str, job: Path) -> None:
        """Remove the received copy when the file has been read (kept while it is pending, so a
        restart can go on: `_resume_files`)."""

        def done(_future: Any) -> None:
            try:
                pending = mem.file_status(fid)["status"] == "pending"
            except NotFound:  # deleted by the user meanwhile
                pending = False
            except Exception:
                return
            if not pending:
                shutil.rmtree(job, ignore_errors=True)

        mem._family.futures[-1].add_done_callback(done)

    def _resume_files(self) -> None:
        if not self.incoming.is_dir():
            return
        for job in sorted(self.incoming.iterdir()):
            try:
                d = json.loads((job / "job.json").read_text(encoding="utf-8"))
                mem = self.view(d["user"])
                mem.file_status(d["id"])
                path = job / d["name"]
                if not path.is_file():
                    raise NotFound(d["name"])
            except (OSError, ValueError, KeyError, ArchiveError):
                shutil.rmtree(job, ignore_errors=True)  # an add that never finished
                continue
            mem._queue(d["id"], path)
            self._watch(mem, d["id"], job)

    @staticmethod
    def _file_line(f: dict[str, Any]) -> str:
        states = {p: s for p, s in sorted(f["processors"].items()) if s != "n/a"}
        if f["status"] == "pending":
            what = "still being read; see file_list"
        elif "done" in states.values():
            what = "read"
        elif "empty" in states.values():
            what = "no text found in it: found only by name, date and note"
        else:
            what = "not read: found only by name, date and note"
        why = [f"{p}: {s}" for p, s in states.items() if s not in ("done", "empty")]
        note = f", note: {f['note']}" if f["note"] else ""
        line = f"{f['id']} {f['name']} ({f['date'][:10]}, {f['kind']}){note}: {what}"
        return line + (f" ({', '.join(why)})" if why else "")

    def _t_file_list(self, user: str | None = None) -> str:
        files = self.view(user).files()
        return "\n".join(self._file_line(f) for f in files) or "no files are saved"
