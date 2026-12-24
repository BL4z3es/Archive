"""The clients of the service: a name, a token and rights for each (ADR-0026).

`ARCHIVE_HOME/clients.json` (mode 600) holds them; of a token only its sha256 is stored.
`ARCHIVE_TOKEN` is not in the file: it is the client `owner`, with all rights. The file is
managed on the server and read again when it changes, so no restart is needed:

    archive client add reader                          # may read facts, nothing else
    archive client add laptop --write --all-users
    archive client add bot --user ada --user can       # chat and file tools for two users
    archive client list | set NAME ... | rotate NAME | remove NAME
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sys
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from archive.service.config import Settings

log = logging.getLogger("archive.clients")

OWNER_NAME = "owner"
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,31}")
COMMON = ""  # the `users` entry of the memory without a user name
# user -> the only client, besides the owner, that can use it ("all users" leaves it out)
RESERVED_USERS = {"axiom": "axiom"}

# Which right a tool needs. A tool in none of the three sets is refused for limited clients.
READ_TOOLS = frozenset(
    [
        "ltm_search",
        "ltm_node",
        "ltm_history",
        "ltm_episodes",
        "limbo_pin",
        "task_start",
        "task_note",
        "task_context",
        "task_end",
        "step_add",
        "step_focus",
        "step_done",
    ]
)  # the task tools return loaded memory
WRITE_TOOLS = frozenset(
    [
        "memory_remember",
        "memory_relate",
        "memory_revise",
        "code_index",
        "code_index_files",
        "code_memo",
    ]
)
USER_TOOLS = frozenset(
    ["chat_save", "chat_recall", "chat_read", "chat_revise", "file_add", "file_list"]
)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogateescape")).hexdigest()


@dataclass(frozen=True, slots=True)
class Client:
    name: str
    read: bool = False
    write: bool = False
    users: frozenset[str] | None = frozenset()  # None: all of them
    key: str = ""  # sha256 of the token; "" for the owner

    @property
    def is_owner(self) -> bool:
        return self.name == OWNER_NAME

    def offers(self, tool: str) -> bool:
        """Whether the client may use the tool at all (what `tools/list` shows)."""
        return (
            self.is_owner
            or (self.read and tool in READ_TOOLS)
            or (self.write and tool in WRITE_TOOLS)
            or (self.users != frozenset() and tool in USER_TOOLS)
        )

    def refusal(self, tool: str, args: dict | str | None) -> str | None:
        """Why this call is not allowed, or None."""
        if self.is_owner:
            return None
        if not self.offers(tool):
            return f"error: not allowed: client {self.name} may not use {tool}"
        if tool not in USER_TOOLS:
            return None
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                return None  # the tool itself refuses it
        user = args.get("user") if isinstance(args, dict) else None
        user = user or COMMON  # as the tools read it: "" and null are the common memory
        if not isinstance(user, str) or self.may_use(user):
            return None  # the tool itself refuses a user that is not text
        return f"error: not allowed: client {self.name} may only use {self.describe_users()}"

    def may_use(self, user: str) -> bool:
        if self.is_owner:
            return True
        if RESERVED_USERS.get(user, self.name) != self.name:
            return False
        return self.users is None or user in self.users

    def describe_users(self) -> str:
        if self.users is None:
            closed = [repr(u) for u in sorted(RESERVED_USERS) if not self.may_use(u)]
            return "every user" + (f" except {', '.join(closed)}" if closed else "")
        names = [repr(u) for u in sorted(self.users) if u != COMMON and self.may_use(u)]
        out = [f"user {', '.join(names)}"] if names else []
        out += ["the common memory (no user)"] if COMMON in self.users else []
        return " and ".join(out) or "no user"

    def describe(self) -> str:
        """The limits, for the MCP `instructions`; "" without limits."""
        if self.is_owner:
            return ""
        may = [
            "read the knowledge graph" if self.read else "",
            "write to the knowledge graph" if self.write else "",
            f"use conversations and files of {self.describe_users()}" if self.users != frozenset()
            else "",
        ]  # fmt: skip
        return (
            f"This connection is the client {self.name}. It may only: "
            f"{'; '.join(m for m in may if m)}. Ignore advice above about other tools."
        )

    def session(self, target: str) -> str:
        """The session key: each client has its own sessions, the owner's keep their old keys."""
        if self.is_owner:
            return target
        return f"mcp:{self.name}:{target.removeprefix('mcp:')}"


OWNER = Client(OWNER_NAME, read=True, write=True, users=None)


def _parse(name: str, row: dict[str, Any]) -> Client:
    users = row["users"]
    if not NAME.fullmatch(name) or name == OWNER_NAME:
        raise ValueError(f"bad client name {name!r}")
    if users != "*" and not (isinstance(users, list) and all(isinstance(u, str) for u in users)):
        raise ValueError(f"client {name}: users must be '*' or a list of names")
    if not re.fullmatch(r"[0-9a-f]{64}", row["token_sha256"]):
        raise ValueError(f"client {name}: bad token_sha256")
    return Client(
        name,
        read=row["read"] is True,
        write=row["write"] is True,
        users=None if users == "*" else frozenset(users),
        key=row["token_sha256"],
    )


class ClientFile:
    """`clients.json`, as the command line changes it."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def rows(self) -> dict[str, dict[str, Any]]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))["clients"]
        except FileNotFoundError:
            return {}

    def save(self, rows: dict[str, dict[str, Any]]) -> None:
        for name, row in rows.items():
            _parse(name, row)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"clients": rows}, fh, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp, self.path)


class ClientRegistry:
    """Who a token belongs to. Used from the HTTP threads."""

    def __init__(self, path: Path, owner_token: str) -> None:
        self.file = ClientFile(path)
        self._owner = token_hash(owner_token)
        self._lock = threading.Lock()
        self._stamp: tuple[int, int, int] | None = None
        self._by_key: dict[str, Client] = {}

    def _clients(self) -> dict[str, Client]:
        with self._lock:
            try:
                st = self.file.path.stat()
                stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
            except OSError:
                self._stamp, self._by_key = None, {}
                return self._by_key
            if stamp != self._stamp:
                self._stamp = stamp
                try:
                    found = [_parse(n, r) for n, r in self.file.rows().items()]
                    self._by_key = {c.key: c for c in found}
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                    self._by_key = {}  # fail closed: only the owner gets in
                    log.error("%s cannot be read, every client but owner is refused: %s",
                              self.file.path, exc)  # fmt: skip
            return self._by_key

    def by_token(self, token: str) -> Client | None:
        return self.by_key(token_hash(token)) if token else None

    def by_key(self, key: str) -> Client | None:
        """The client whose token has this sha256 now (OAuth grants keep it)."""
        if hmac.compare_digest(key, self._owner):
            return OWNER
        return self._clients().get(key)


# ----------------------------------------------------------------- command line
def add_parser(sub: Any) -> None:
    p = sub.add_parser("client", help="tokens and rights of the service's clients")
    cmd = p.add_subparsers(dest="action", required=True)
    for action, text in (
        ("add", "make a client and print its token (once)"),
        ("set", "replace the rights of a client; its token stays"),
    ):
        c = cmd.add_parser(action, help=text)
        c.add_argument("name")
        c.add_argument("--no-read", dest="read", action="store_false",
                       help="no reading of facts, no tasks (default: allowed)")  # fmt: skip
        c.add_argument("--write", action="store_true", help="write facts")
        c.add_argument("--user", action="append", default=[], metavar="NAME",
                       help="a user the chat and file tools may name (repeatable)")  # fmt: skip
        c.add_argument("--common", action="store_true",
                       help="chat and file tools without a user name")  # fmt: skip
        c.add_argument("--all-users", action="store_true", help="every user and the common memory")
    cmd.add_parser("list", help="the clients and their rights")
    for action, text in (("rotate", "give a client a new token"), ("remove", "shut a client out")):
        cmd.add_parser(action, help=text).add_argument("name")


def _users(a: argparse.Namespace) -> str | list[str]:
    if a.all_users:
        if a.user or a.common:
            raise ValueError("--all-users already includes --user and --common")
        return "*"
    if not all(a.user):
        raise ValueError("--user needs a name; use --common for the memory without a user")
    for user in a.user:
        if RESERVED_USERS.get(user, a.name) != a.name:
            raise ValueError(f"only client {RESERVED_USERS[user]} and {OWNER_NAME} can use {user}")
    return sorted({*a.user, *([COMMON] if a.common else [])})


def run(a: argparse.Namespace, settings: Settings) -> int:
    file = ClientFile(settings.clients_path)
    try:
        rows = file.rows()
        if a.action == "list":
            for name in sorted(rows):
                c = _parse(name, rows[name])
                facts = " and ".join(r for r in ("read", "write") if getattr(c, r)) or "no access"
                print(f"{name}: facts: {facts}; chat and files: {c.describe_users()}")
            print(f"{OWNER_NAME}: everything (ARCHIVE_TOKEN)")
            return 0
        name = a.name
        if name == OWNER_NAME:
            raise ValueError(f"{OWNER_NAME} is the client of ARCHIVE_TOKEN; change it there")
        if not NAME.fullmatch(name):
            raise ValueError("a name is 1 to 32 characters of a-z 0-9 . _ - (first: a-z 0-9)")
        if a.action == "add" and name in rows:
            raise ValueError(f"client {name} exists; use set or rotate")
        if a.action != "add" and name not in rows:
            raise ValueError(f"no client {name}")
        row = dict(rows.get(name, {}))
        if a.action in ("add", "set"):
            row.update(read=a.read, write=a.write, users=_users(a))
            if not (a.read or a.write or row["users"]):
                raise ValueError(
                    "--no-read leaves no right: add --write, --user, --common or --all-users"
                )
        token = None
        if a.action in ("add", "rotate"):
            token = secrets.token_urlsafe(32)
            row["token_sha256"] = token_hash(token)
            row.setdefault("created_at", datetime.now(UTC).isoformat(timespec="seconds"))
        if a.action == "remove":
            del rows[name]
        else:
            rows[name] = row
        file.save(rows)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"error: {type(exc).__name__ + ': ' if not isinstance(exc, ValueError) else ''}{exc}",
              file=sys.stderr)  # fmt: skip
        return 1
    if token is not None:
        print(f"token of {name} (shown once): {token}")
    else:
        print(f"ok: {name} {'removed' if a.action == 'remove' else 'changed'}")
    return 0
