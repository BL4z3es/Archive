"""The Archive MCP service: one process that every agent connects to by URL (ADR-0019).

    archive serve             # foreground, under systemd on the server

Listens on 127.0.0.1 and speaks MCP over Streamable HTTP (`mcp_http`); a reverse
proxy (Caddy) serves it publicly. Every request needs `Authorization: Bearer
<token>` (or the token as the last path part of `/mcp/<token>`, for hosts that
cannot send headers): `ARCHIVE_TOKEN`, which may do everything, or the token of a
client with its own name and rights (`clients`, ADR-0026). Hosted: `ARCHIVE_PORT`
and `ARCHIVE_TOKEN` fix the port and token. Without them (tests, a quick local run) the
port and token are random and written to `daemon.json` in `ARCHIVE_HOME`.
All store and embedder work runs on one worker thread: the SQLite connection
is bound to the thread that made it, and one writer keeps results
deterministic (R6). The model loads on that thread while the HTTP server
already answers `/v1/health` (with `ready: false`).

| Route | Body | Returns |
|---|---|---|
| `POST /mcp`, `POST /mcp/<token>` | JSON-RPC | MCP, Streamable HTTP (`mcp_http`) |
| `GET /v1/health` | - | `{ok, ready, error, version, embedder, pid, sessions}` (deploy check) |
| `/connect...` (no auth) | JSON | the plugin's connect page and pairing (`connect`, ADR-0020) |
| `GET /rm/widgets`, `GET /rm/health` | - | numbers for Remote Manager (`dashboard`, ADR-0028) |
| `/.well-known/oauth-*`, `/oauth/*` | form, JSON | OAuth 2.1 for Desktop, claude.ai (ADR-0021) |

`/mcp` also accepts OAuth access tokens; a 401 there names the resource metadata
(`WWW-Authenticate: Bearer resource_metadata=...`) so OAuth clients can sign in.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import signal
import sqlite3
import threading
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, TypeVar

from archive.context.tools import TOOL_SPECS
from archive.contracts import Clock, Embedder, LongTermStore, utcnow
from archive.service import dashboard
from archive.service.agent_tools import AGENT_SPECS, AgentTools
from archive.service.clients import OWNER, Client, ClientRegistry
from archive.service.config import Settings, build_id
from archive.service.connect import PairingStore
from archive.service.connect import handle as connect_handle
from archive.service.conversations import CHAT_SPECS, CHAT_TOOLS, ConversationTools
from archive.service.mcp_http import McpHandler
from archive.service.oauth import OAuth, metadata_url, resource_url
from archive.service.provenance import StampedStore
from archive.service.sessions import SessionRegistry

log = logging.getLogger("archive.daemon")
T = TypeVar("T")
MAX_BODY = 4 * 1024 * 1024


def package_version() -> str:
    try:
        from importlib.metadata import version

        return version("archive-memory")
    except Exception:
        return "0+unknown"


def fetch_model(name: str) -> None:
    """Download the service's default model on first start, as the plugin's local install and a
    new server expect (ADR-0023). The library itself never downloads (`archive.modelhome`)."""
    if name != "gemma":
        return
    from archive import modelhome
    from archive.embed import gemma

    if modelhome.local_dir(name, gemma.FILES) or modelhome.hf_cache_dir(name, gemma.FILES):
        return
    from huggingface_hub import snapshot_download

    log.info("downloading %s (about 1.2 GB, Gemma terms: https://ai.google.dev/gemma/terms)", name)
    snapshot_download(gemma.REPO, revision=gemma.REVISION, allow_patterns=gemma.FILES)


def backup_before_upgrade(path: Path) -> Path | None:
    """Copy a memory file of an older schema next to itself before the store upgrades it: older
    code refuses the upgraded file, so a rollback needs this copy (ADR-0023). Raises if the copy
    fails; the file is then left as it was."""
    from archive.ltm.sqlite_store import SCHEMA_VERSION

    if not path.exists():
        return None
    src = sqlite3.connect(path)
    try:
        if not src.execute("SELECT 1 FROM sqlite_master WHERE name = 'meta'").fetchone():
            return None
        row = src.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        version = int(row[0]) if row else 1
        out = path.with_name(f"{path.stem}.schema{version}.bak{path.suffix}")
        if version >= SCHEMA_VERSION or out.exists():
            return None
        tmp = out.with_name(out.name + ".tmp")
        tmp.unlink(missing_ok=True)
        os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
        os.replace(tmp, out)
    finally:
        src.close()
    log.info("schema %s -> %s: copy of the memory kept at %s", version, SCHEMA_VERSION, out)
    return out


class Engine:
    """The shared store, embedder and sessions, used only from one worker thread."""

    def __init__(
        self,
        settings: Settings,
        *,
        store: LongTermStore | None = None,
        embedder: Embedder | None = None,
        clock: Clock = utcnow,
        persist: bool = True,
    ) -> None:
        self.settings = settings
        self.build = build_id()
        self.ready = threading.Event()
        self.error: str | None = None
        self.embedder_id: str | None = None
        self.registry: SessionRegistry | None = None
        self.store: StampedStore | None = None  # every write through it names its client
        self.conversations: ConversationTools | None = None
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="archive-worker")
        self._pool.submit(self._load, store, embedder, clock, persist)

    def _load(self, store, embedder, clock, persist) -> None:
        try:
            from archive.embed import get_embedder

            if embedder is None:
                fetch_model(self.settings.embedder)
            emb = embedder or get_embedder(self.settings.embedder)
            if store is None:
                from archive.ltm.sqlite_store import SQLiteLTM

                backup_before_upgrade(self.settings.db_path)
                store = SQLiteLTM(self.settings.db_path, emb.embedder_id, clock=clock)
            self.store = StampedStore(store)
            self.registry = SessionRegistry(self.store, emb, self.settings, clock=clock,
                                            persist=persist)  # fmt: skip
            self.conversations = ConversationTools(self.settings, emb, clock)
            self.embedder_id = emb.embedder_id
            log.info("ready: embedder %s, store %s", emb.embedder_id, self.settings.db_path)
        except Exception as exc:  # reported through /v1/health and every call
            self.error = f"{type(exc).__name__}: {exc}"
            log.error("load failed:\n%s", traceback.format_exc())
        finally:
            self.ready.set()

    def run(self, fn: Callable[[], T]) -> T:
        return self._pool.submit(fn).result()

    @staticmethod
    def specs() -> list[dict]:
        return list(TOOL_SPECS) + list(AGENT_SPECS) + list(CHAT_SPECS)

    def _run_as(self, client: Client, fn: Callable[[], T]) -> T:
        """`run`, with the nodes it writes recorded as this client's (ADR-0026)."""

        def job() -> T:
            if self.store is None:  # the load failed; `fn` says so
                return fn()
            with self.store.written_by(client.name):
                return fn()

        return self.run(job)

    def _tools(self, session: str, client: Client) -> AgentTools:
        assert self.registry is not None
        reg = self.registry
        sess = reg.get(session)
        sess.ms.archive_tasks = client.write  # a task that ends becomes a node
        return AgentTools(sess, on_change=reg.save)

    def _guarded(self, what: str, client: Client, fn: Callable[[], str]) -> str:
        def job() -> str:
            if self.error is not None or self.registry is None:
                return f"error: Archive daemon could not start: {self.error}"
            try:
                return fn()
            except Exception as exc:  # a bug must not kill the daemon
                log.error("%s failed:\n%s", what, traceback.format_exc())
                return f"error: internal {type(exc).__name__}: {exc}"

        return self._run_as(client, job)

    def call(self, session: str, tool: str, args: dict | str | None, client: Client = OWNER) -> str:
        refused = client.refusal(tool, args)
        if refused:
            return refused
        if tool in ("code_index", "code_index_files"):
            return self._index(tool, args, client)
        if tool in CHAT_TOOLS:
            return self._guarded(f"call {tool}", client, lambda: self._chat(tool, args))
        return self._guarded(
            f"call {tool}", client, lambda: self._tools(session, client).call(tool, args)
        )

    def _chat(self, tool: str, args: dict | str | None) -> str:
        assert self.conversations is not None
        return self.conversations.call(tool, args)

    def _index(self, tool: str, args: dict | str | None, client: Client) -> str:
        """code_index / code_index_files off the worker: parsing here, store steps queued
        one by one, so other agents' calls run between them."""
        from archive.code import index_path, index_sources, parse_index_files
        from archive.service.redact import redact_value

        self.run(lambda: None)  # wait for the model load
        if self.error is not None or self.registry is None:
            return f"error: Archive daemon could not start: {self.error}"
        reg = self.registry

        def run(step: Callable[[], None]) -> None:
            self._run_as(client, step)

        try:
            data = json.loads(args) if isinstance(args, str) else (args or {})
            if tool == "code_index":
                path = str(data["path"])
            else:
                data, _ = redact_value(data)  # nothing secret-shaped is written (R4)
                repo, sources = parse_index_files(data.get("repo"), data.get("files"))
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            usage = '{"path": ...}' if tool == "code_index" else '{"repo": ..., "files": [...]}'
            return f"error: bad arguments for {tool}: give {usage} ({exc})"
        try:
            if tool == "code_index":
                rep = index_path(reg.store, reg.embedder, path, run=run)
            else:
                rep = index_sources(reg.store, reg.embedder, repo, sources, run=run)
        except (OSError, ValueError) as exc:
            return f"error: {type(exc).__name__}: {exc}"
        except Exception as exc:
            log.error("%s failed:\n%s", tool, traceback.format_exc())
            return f"error: internal {type(exc).__name__}: {exc}"
        return f"ok: {rep.summary()}"

    def sessions(self) -> int:
        return 0 if self.registry is None else len(self.registry.keys())

    def close(self) -> None:
        def job() -> None:
            if self.conversations is not None:
                self.conversations.close()
            if self.registry is not None:
                self.registry.store.close()

        try:
            self.run(job)
        finally:
            self._pool.shutdown(wait=True)


# --------------------------------------------------------------------- HTTP
class _Server(ThreadingHTTPServer):
    daemon_threads = True
    engine: Engine
    token: str
    hosted: bool = False
    mcp: McpHandler
    pairings: PairingStore
    clients: ClientRegistry
    oauth: OAuth
    started: datetime


_PAGE_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)
_LOCAL_ORIGINS = ("http://127.0.0.1", "http://localhost", "https://127.0.0.1", "https://localhost")


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        log.debug("%s " + format, self.address_string(), *args)

    def _close_on_error(self, code: int) -> None:
        """An error reply may leave the request body unread. On a kept-alive connection
        (a reverse proxy reuses them) those bytes would be parsed as the next request
        line (501), so close the connection instead."""
        if code >= 400:
            self.send_header("Connection", "close")
            self.close_connection = True

    def _send(self, code: int, obj: dict[str, Any], headers: dict[str, str] | None = None) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self._close_on_error(code)
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> Client | None:
        """The client that sent the request; None: 401 sent."""
        got = self.headers.get("Authorization", "")
        bearer = got[7:].strip() if got[:7].lower() == "bearer " else ""
        client = self.server.clients.by_token(bearer) or self.server.oauth.client_of(
            bearer, resource_url(self.headers)
        )
        if client is not None:
            return client
        challenge = 'Bearer realm="archive"'
        meta = metadata_url(self.headers)
        if meta:
            challenge += f', resource_metadata="{meta}"'
        self._send(401, {"error": "unauthorized"}, {"WWW-Authenticate": challenge})
        return None

    def _oauth(self, method: str) -> bool:
        """OAuth discovery, registration, consent and token routes (ADR-0021)."""
        from archive.service.oauth import PATHS

        if self.path.split("?", 1)[0].rstrip("/") not in PATHS:
            return False
        body = b""
        if method == "POST":
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = -1
            if n < 0 or n > 64 * 1024:
                self._send(413, {"error": "body too large"})
                return True
            body = self.rfile.read(n) if n else b""
        reply = self.server.oauth.handle(method, self.path, self.headers, body)
        if reply is None:
            return False
        status, headers, data = reply
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self._close_on_error(status)
        self.end_headers()
        self.wfile.write(data)
        return True

    # ----------------------------------------------------------------- MCP
    def _mcp_route(self) -> tuple[bool, Client | None]:
        """Whether this is an MCP path, and the client that sent it (None: 401 sent)."""
        path = self.path.split("?", 1)[0]
        if path in ("/mcp", "/mcp/"):
            return True, self._authorized()
        if path.startswith("/mcp/"):
            got = path.removeprefix("/mcp/").strip("/")
            client = self.server.clients.by_token(got)
            if client is None:
                self._send(401, {"error": "unauthorized"})
            return True, client
        return False, None

    def _origin_ok(self) -> bool:
        """Local daemon: refuse browser pages from other sites (DNS rebinding)."""
        origin = self.headers.get("Origin")
        if self.server.hosted or not origin or origin.startswith(_LOCAL_ORIGINS):
            return True
        self._send(403, {"error": "origin not allowed"})
        return False

    def _mcp_post(self, client: Client) -> None:
        if not self._origin_ok():
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            self._send(413, {"error": "body too large"})
            return
        try:
            body = json.loads(self.rfile.read(n) if n else b"")
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send(400, {"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "parse error"}})  # fmt: skip
            return
        sid = self.headers.get("Mcp-Session-Id") or None
        resp, new_sid = self.server.mcp.handle_body(body, sid, client)
        if resp is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        out = json.dumps(resp, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if new_sid:
            self.send_header("Mcp-Session-Id", new_sid)
        self._write_chunked(out)

    def _write_chunked(self, data: bytes) -> None:
        """Send `data` with real chunked framing instead of Content-Length (T-133).

        An HTTPS-scanning antivirus (Norton on Windows) turned Content-Length replies into
        `Transfer-Encoding: chunked` without framing the body, so strict clients (Claude
        Code) failed; replies that were chunked at the source passed through it intact.
        Chunked framing is plain HTTP/1.1 that every client and Caddy handle."""
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for i in range(0, len(data), 16384):
            piece = data[i : i + 16384]
            self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
        self.wfile.write(b"0\r\n\r\n")

    def _mcp_no_stream(self) -> None:
        """GET (server stream) and DELETE (end session): nothing to do here."""
        is_mcp, client = self._mcp_route()
        if not is_mcp:
            self._send(404, {"error": f"no route {self.path}"})
        elif client is not None:
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.send_header("Content-Length", "0")
            self._close_on_error(405)
            self.end_headers()

    # ------------------------------------------------------------- connect
    def _connect(self, method: str) -> bool:
        """The plugin's connect page and pairing API (no auth, ADR-0020)."""
        path = self.path.split("?", 1)[0]
        if path != "/connect" and not path.startswith("/connect/"):
            return False
        body: Any = None
        if method == "POST":
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = -1
            if n < 0 or n > 16 * 1024:
                self._send(413, {"error": "body too large"})
                return True
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send(400, {"error": "bad JSON"})
                return True
        status, out = connect_handle(self.server.pairings, method, self.path, self.headers, body)
        if isinstance(out, str):
            data = out.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", _PAGE_CSP)
            self.end_headers()
            self.wfile.write(data)
        else:
            self._send(status, out)
        return True

    # ----------------------------------------------------------- dashboard
    def _dashboard(self) -> bool:
        """Numbers for Remote Manager on the same machine (no token, ADR-0028)."""
        path = self.path.split("?", 1)[0]
        if path not in ("/rm/widgets", "/rm/health") or not dashboard.asked_by_rm(self.headers):
            return False
        eng = self.server.engine
        state = {"ready": eng.ready.is_set() and eng.error is None, "error": eng.error}
        if path == "/rm/health":
            self._send(*dashboard.health(**state))
            return True
        doc = dashboard.widgets(
            eng.settings,
            **state,
            version=package_version(),
            embedder=eng.embedder_id,
            sessions=eng.sessions(),
            started=self.server.started,
        )
        self._send(200, doc)
        return True

    def do_DELETE(self) -> None:
        self._mcp_no_stream()

    def do_GET(self) -> None:
        if self._oauth("GET") or self._connect("GET") or self._dashboard():
            return
        if self.path.split("?", 1)[0].startswith("/mcp"):
            self._mcp_no_stream()
            return
        if not self._authorized():
            return
        eng = self.server.engine
        if self.path == "/v1/health":
            self._send(200, {
                "ok": True,
                "ready": eng.ready.is_set() and eng.error is None,
                "error": eng.error,
                "version": package_version(),
                "embedder": eng.embedder_id,
                "pid": os.getpid(),
                "build": eng.build,
                "sessions": eng.sessions(),
            })  # fmt: skip
        else:
            self._send(404, {"error": f"no route {self.path}"})

    def do_POST(self) -> None:
        if self._oauth("POST") or self._connect("POST"):
            return
        is_mcp, client = self._mcp_route()
        if not is_mcp:
            if self._authorized():
                self._send(404, {"error": f"no route {self.path}"})
        elif client is not None:
            self._mcp_post(client)


# --------------------------------------------------------------------- lock
class SingleInstance:
    """An OS file lock held for the daemon's lifetime; released by the OS if it dies."""

    def __init__(self, path: os.PathLike) -> None:
        self._f = open(path, "a+b")  # noqa: SIM115 (held open on purpose)

    def acquire(self) -> bool:
        try:
            self._f.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def release(self) -> None:
        try:
            if os.name == "nt":
                import msvcrt

                self._f.seek(0)
                msvcrt.locking(self._f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._f.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self._f.close()


def _write_info(settings: Settings, info: dict[str, Any]) -> None:
    tmp = settings.info_path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(info, fh)
    os.replace(tmp, settings.info_path)


def serve(
    settings: Settings,
    *,
    port: int = 0,
    on_ready: Callable[[_Server], None] | None = None,
    **engine_kwargs: Any,
) -> int:
    """Run the service until SIGTERM (or `server.shutdown()`). Returns an exit code."""
    settings.home.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = SingleInstance(settings.lock_path)
    if not lock.acquire():
        log.info("another daemon holds %s", settings.lock_path)
        lock.release()
        return 0
    engine = Engine(settings, **engine_kwargs)
    server = _Server(("127.0.0.1", port or settings.port), _Handler)
    server.engine = engine
    server.started = datetime.now(UTC)
    server.token = settings.token or secrets.token_urlsafe(32)
    server.hosted = bool(settings.token)
    server.mcp = McpHandler(engine.specs, engine.call, package_version())
    server.pairings = PairingStore()
    server.clients = ClientRegistry(settings.clients_path, server.token)
    server.oauth = OAuth(settings.home / "oauth.json", server.clients)
    info = {
        "pid": os.getpid(),
        "port": server.server_address[1],
        "token": server.token,
        "version": package_version(),
        "started_at": server.started.isoformat(),
    }
    _write_info(settings, info)
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: threading.Thread(target=server.shutdown).start())
    log.info("listening on 127.0.0.1:%s (pid %s)", info["port"], info["pid"])
    if on_ready is not None:
        on_ready(server)
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        server.server_close()
        try:
            cur = json.loads(settings.info_path.read_text(encoding="utf-8"))
            if cur.get("pid") == os.getpid():
                settings.info_path.unlink()
        except (OSError, ValueError):
            pass
        engine.close()
        lock.release()
        log.info("stopped")
    return 0
