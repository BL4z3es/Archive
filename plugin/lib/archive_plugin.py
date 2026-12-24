"""Archive plugin for Claude Code: a thin client of an Archive MCP server (T-131, ADR-0020).

Stdlib only, Python 3.9+, macOS / Linux / Windows. Run through `scripts/archive`.

    archive connect start [--server URL]   pairing code + link to the connect page
    archive connect wait [--timeout S]     finish the pairing chosen on the page
    archive connect --url URL --token T    connect without the browser
    archive connect --local                install and run Archive on this machine
    archive status | disconnect
    archive local start|stop|status        the local server (local mode)
    archive index PATH [--repo NAME]       send a repo's Python files to the server
    archive import scan [...]              digest local memory for /archive:import
    archive import mark MANIFEST [...]     record what was imported
    archive hook EVENT                     Claude Code hooks (stdin JSON, never fails)

Client state lives in ~/.archive (ARCHIVE_CLIENT_HOME): client.json (url, token,
mode; mode 600), pending.json (an open pairing), local/ (local server),
import-state.json, recall/ (what each conversation was already shown).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

VERSION = "0.4.0"
DEFAULT_SERVER = "https://mcp.nebula-studios.net/archive"
PACKAGE = (
    "archive-memory[embed,files] @ https://github.com/BL4z3es/Archive/archive/refs/heads/main.zip"
)
PACKAGE_PLAIN = "archive-memory @ https://github.com/BL4z3es/Archive/archive/refs/heads/main.zip"
MCP_NAME = "archive"
UA = f"archive-plugin/{VERSION}"
TOOL_RE = re.compile(r"^mcp__.*archive.*__(?P<tool>[a-z_]+)$", re.IGNORECASE)
WRITE_TOOLS = {"memory_remember", "memory_revise", "memory_relate", "code_memo", "task_note",
               "task_end", "code_index", "code_index_files", "chat_save", "chat_revise",
               "file_add"}  # fmt: skip

WINDOWS = os.name == "nt"


# ------------------------------------------------------------------ files
def home() -> Path:
    return Path(os.environ.get("ARCHIVE_CLIENT_HOME") or Path.home() / ".archive").expanduser()


def config_path() -> Path:
    return home() / "client.json"


def _read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data: Any, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    if private:
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    else:
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def load_config() -> dict[str, Any]:
    cfg = _read_json(config_path(), {}) or {}
    cfg = cfg if isinstance(cfg, dict) else {}
    url = os.environ.get("ARCHIVE_CLIENT_URL")
    if url and not cfg.get("url"):  # cloud sessions have no client.json
        # Without a token variable, a network secret on the host adds the real header.
        token = os.environ.get("ARCHIVE_CLIENT_TOKEN") or "network-secret"
        cfg = {**cfg, "url": url, "token": token}
    return cfg


def connected(cfg: dict[str, Any] | None = None) -> bool:
    cfg = load_config() if cfg is None else cfg
    return bool(cfg.get("url") and cfg.get("token"))


# ------------------------------------------------------------------- HTTP
class ArchiveError(Exception):
    pass


def dechunk(raw: bytes) -> bytes:
    """Decode a chunked body, or return it unchanged if it is not really chunked.

    Some HTTPS-scanning antivirus proxies (seen with Norton on Windows, 2026-12-18)
    label a reply `Transfer-Encoding: chunked` but pass the body through unframed;
    Python's own decoder then fails. The Archive server always sends Content-Length."""
    out, pos = [], 0
    while True:
        end = raw.find(b"\r\n", pos)
        if end < 0:
            return raw
        try:
            size = int(raw[pos:end].split(b";", 1)[0].strip(), 16)
        except ValueError:
            return raw
        if size == 0:
            return b"".join(out)
        start = end + 2
        if start + size > len(raw):
            return raw
        out.append(raw[start : start + size])
        pos = start + size
        if raw[pos : pos + 2] == b"\r\n":
            pos += 2


def _complete(buf: bytes) -> bool:
    if buf.endswith(b"0\r\n\r\n"):
        return True
    try:
        json.loads(dechunk(buf).decode("utf-8"))
        return True
    except ValueError:
        return False


def _read_raw_chunked(resp: http.client.HTTPResponse) -> bytes:
    """Read a reply labelled chunked as raw bytes, stopping at the end marker or as soon as
    the body is complete JSON (a proxy may keep the connection open), then dechunk it."""
    buf = b""
    while True:
        piece = resp.fp.read1(65536) if resp.fp else b""
        if not piece:
            break
        buf += piece
        if _complete(buf):
            break
    return dechunk(buf)


def _send(method: str, url: str, data: bytes | None, headers: dict[str, str],
          timeout: float) -> tuple[int, bytes, Any]:  # fmt: skip
    """One request. Reads the body to EOF and decodes chunking leniently (see dechunk)."""
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError(f"not an http(s) URL: {url}")
    if urllib.request.getproxies().get(u.scheme) and not urllib.request.proxy_bypass(u.hostname):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), exc.headers
    cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    conn = cls(u.hostname, u.port, timeout=timeout)
    try:
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        conn.request(method, path, body=data, headers={**headers, "Connection": "close"})
        resp = conn.getresponse()
        if "chunked" not in (resp.headers.get("Transfer-Encoding") or "").lower():
            return resp.status, resp.read(), resp.headers
        return resp.status, _read_raw_chunked(resp), resp.headers
    finally:
        conn.close()


def http_json(method: str, url: str, body: Any = None, headers: dict[str, str] | None = None,
              timeout: float = 10.0) -> tuple[int, Any, Any]:  # fmt: skip
    data = None if body is None else json.dumps(body).encode("utf-8")
    hdrs = {"User-Agent": UA, "Accept": "application/json, text/event-stream"}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    hdrs.update(headers or {})
    try:
        status, raw, resp_headers = _send(method, url, data, hdrs, timeout)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ArchiveError(f"cannot reach {url}: {reason}") from exc
    text = raw.decode("utf-8", "replace")
    if "text/event-stream" in (resp_headers.get("Content-Type") or ""):
        lines = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")]
        text = lines[-1] if lines else ""
    try:
        parsed = json.loads(text) if text.strip() else None
    except ValueError:
        parsed = text
    return status, parsed, resp_headers


class Mcp:
    """Calls tools on an Archive MCP endpoint (plain JSON-RPC over HTTP POST)."""

    def __init__(self, url: str, token: str, timeout: float = 30.0) -> None:
        self.url, self.token, self.timeout = url, token, timeout
        self._id = 0

    def rpc(self, method: str, params: dict[str, Any] | None = None,
            timeout: float | None = None) -> Any:  # fmt: skip
        self._id += 1
        msg = {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}}
        status, data, _ = http_json("POST", self.url, msg,
                                    {"Authorization": f"Bearer {self.token}"},
                                    timeout or self.timeout)  # fmt: skip
        if status == 401:
            raise ArchiveError("the server refused the token (401)")
        if status >= 400 or not isinstance(data, dict):
            raise ArchiveError(f"unexpected reply from {self.url} (HTTP {status})")
        if "error" in data:
            raise ArchiveError(str(data["error"].get("message", data["error"])))
        return data.get("result")

    def tools(self) -> list[str]:
        res = self.rpc("tools/list") or {}
        return [t.get("name", "") for t in res.get("tools", [])]

    def call(self, name: str, args: dict[str, Any], timeout: float | None = None) -> str:
        res = self.rpc("tools/call", {"name": name, "arguments": args}, timeout) or {}
        text = "".join(c.get("text", "") for c in res.get("content", []) if isinstance(c, dict))
        if res.get("isError"):
            raise ArchiveError(text or f"{name} failed")
        return text


def client(timeout: float = 30.0) -> Mcp:
    cfg = load_config()
    if not connected(cfg):
        raise ArchiveError("Archive is not connected: run /archive:connect")
    return Mcp(cfg["url"], cfg["token"], timeout)


def verify(url: str, token: str) -> int:
    """Number of tools the server offers; raises ArchiveError if it is not Archive."""
    names = Mcp(url, token, timeout=20).tools()
    # a client sees only the tools its token allows (ADR-0026): any one of these will do
    if not {"memory_remember", "ltm_search", "chat_recall"} & set(names):
        raise ArchiveError(f"{url} answered, but it is not an Archive server")
    return len(names)


# ------------------------------------------------------- MCP registration
def claude_cli() -> str | None:
    found = shutil.which("claude")
    if found:
        return found
    for cand in (Path.home() / ".local/bin/claude", Path.home() / ".claude/local/claude"):
        if cand.exists():
            return str(cand)
    return None


def mcp_add_command(url: str, token: str) -> list[str]:
    return ["claude", "mcp", "add", "--transport", "http", "--scope", "user", MCP_NAME, url,
            "--header", f"Authorization: Bearer {token}"]  # fmt: skip


def register_mcp(url: str, token: str) -> tuple[bool, str]:
    """Add the server to Claude Code (user scope). Returns (ok, detail)."""
    exe = claude_cli()
    cmd = mcp_add_command(url, token)
    if exe is None:
        return False, "the `claude` command was not found"
    subprocess.run([exe, "mcp", "remove", MCP_NAME, "--scope", "user"],
                   capture_output=True, text=True, timeout=60)  # fmt: skip
    r = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        return False, (r.stderr or r.stdout).strip()[:400]
    return True, "added"


def unregister_mcp() -> None:
    exe = claude_cli()
    if exe:
        subprocess.run([exe, "mcp", "remove", MCP_NAME, "--scope", "user"],
                       capture_output=True, text=True, timeout=60)  # fmt: skip


# ----------------------------------------------------------- local server
def local_dir() -> Path:
    return home() / "local"


def _venv_bin(name: str) -> Path:
    env = local_dir() / "env"
    return env / ("Scripts" if WINDOWS else "bin") / (name + (".exe" if WINDOWS else ""))


def _free_port(start: int = 8742) -> int:
    for port in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise ArchiveError("no free port between 8742 and 8791")


def local_health(cfg: dict[str, Any], timeout: float = 1.5) -> dict[str, Any] | None:
    loc = cfg.get("local") or {}
    if not loc.get("port"):
        return None
    try:
        status, data, _ = http_json("GET", f"http://127.0.0.1:{loc['port']}/v1/health", None,
                                    {"Authorization": f"Bearer {cfg.get('token', '')}"},
                                    timeout)  # fmt: skip
    except ArchiveError:
        return None
    return data if status == 200 and isinstance(data, dict) else None


def local_start(cfg: dict[str, Any], wait: float = 60.0) -> None:
    """Start the local server in the background if it is not running."""
    if local_health(cfg):
        return
    loc = cfg["local"]
    exe = _venv_bin("archive")
    if not exe.exists():
        raise ArchiveError(f"local Archive is not installed ({exe} missing): run /archive:connect")
    env = dict(os.environ, ARCHIVE_HOME=str(loc["data"]), ARCHIVE_TOKEN=cfg["token"],
               ARCHIVE_PORT=str(loc["port"]), ARCHIVE_EMBEDDER=loc.get("embedder", "gemma"))  # fmt: skip
    log = open(local_dir() / "server.log", "ab")
    kw: dict[str, Any] = {"stdin": subprocess.DEVNULL, "stdout": log, "stderr": log, "env": env}
    if WINDOWS:
        kw["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    proc = subprocess.Popen([str(exe), "serve"], **kw)
    (local_dir() / "server.pid").write_text(str(proc.pid))
    deadline = time.time() + wait
    while time.time() < deadline:
        if local_health(cfg):
            return
        if proc.poll() is not None:
            raise ArchiveError(f"the local server exited; see {local_dir() / 'server.log'}")
        time.sleep(0.5)
    raise ArchiveError("the local server did not answer in time")


def local_stop() -> bool:
    pid_file = local_dir() / "server.pid"
    try:
        pid = int(pid_file.read_text().strip())
    except (OSError, ValueError):
        return False
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        else:
            os.kill(pid, 15)
    except OSError:
        pass
    pid_file.unlink(missing_ok=True)
    return True


def local_install(progress: Callable[[str], None]) -> dict[str, Any]:
    """Install Archive into ~/.archive/local/env, start it, return a config."""
    if sys.version_info < (3, 11):
        raise ArchiveError(
            f"a local install needs Python 3.11 or newer (this is {sys.version.split()[0]})"
        )
    d = local_dir()
    d.mkdir(parents=True, exist_ok=True)
    py = _venv_bin("python")
    if not py.exists():
        progress("Creating a Python environment...")
        subprocess.run([sys.executable, "-m", "venv", str(d / "env")], check=True,
                       capture_output=True)  # fmt: skip
    progress("Installing Archive and its embedding model runtime (a few minutes the first time)...")
    embedder = "gemma"
    r = subprocess.run([str(py), "-m", "pip", "install", "--upgrade", "--quiet", PACKAGE],
                       capture_output=True, text=True)  # fmt: skip
    if r.returncode != 0:
        progress("The embedding runtime has no wheel here; installing the light version...")
        r = subprocess.run([str(py), "-m", "pip", "install", "--upgrade", "--quiet", PACKAGE_PLAIN],
                           capture_output=True, text=True)  # fmt: skip
        if r.returncode != 0:
            raise ArchiveError("pip install failed: " + (r.stderr or r.stdout).strip()[-400:])
        embedder = "hashing"
    old = load_config()
    old_loc = old.get("local") or {}
    token = old.get("token") if old.get("mode") == "local" else None
    cfg = {
        "mode": "local",
        "token": token or secrets.token_urlsafe(32),
        "local": {
            "port": old_loc.get("port") or _free_port(),
            "data": str(d / "data"),
            "embedder": old_loc.get("embedder", embedder),
        },  # fmt: skip
    }
    cfg["url"] = f"http://127.0.0.1:{cfg['local']['port']}/mcp"
    progress("Starting the local server (it downloads the model on first start)...")
    local_start(cfg, wait=90)
    return cfg


# ----------------------------------------------------------------- connect
def finish_connect(cfg: dict[str, Any], out: Callable[[str], None] = print) -> str:
    """Save the config and register the MCP server. Returns a one-line summary."""
    cfg = {**load_config(), **cfg, "connected_at": datetime.now(timezone.utc).isoformat()}
    cfg.setdefault("recall", True)
    cfg.setdefault("block_local_memory", True)
    cfg.setdefault("stop_nudge", True)
    _write_json(config_path(), cfg, private=True)
    ok, detail = register_mcp(cfg["url"], cfg["token"])
    if ok:
        out(f"Registered the `{MCP_NAME}` MCP server in Claude Code (user scope).")
    else:
        out(f"Could not register the MCP server automatically ({detail}). Run this once:")
        out("  " + " ".join(_quote(a) for a in mcp_add_command(cfg["url"], cfg["token"])))
    return f"Connected to {cfg['url']}"


def _quote(arg: str) -> str:
    return arg if re.fullmatch(r"[\w@%+=:,./-]+", arg) else '"' + arg.replace('"', '\\"') + '"'


def cmd_connect(a: argparse.Namespace) -> int:
    if a.url or a.token:
        if not (a.url and a.token):
            print("give both --url and --token", file=sys.stderr)
            return 2
        n = verify(a.url, a.token)
        print(finish_connect({"mode": "remote", "url": a.url, "token": a.token}))
        print(f"{n} tools available. Start a new Claude Code session to load them.")
        return 0
    if a.local:
        cfg = local_install(lambda m: print(m, flush=True))
        print(finish_connect(cfg))
        print("Start a new Claude Code session to load the Archive tools.")
        return 0
    if a.action == "start":
        return connect_start(a.server, a.no_browser)
    if a.action == "wait":
        return connect_wait(a.timeout)
    print("usage: archive connect start | wait | --url U --token T | --local", file=sys.stderr)
    return 2


def connect_start(server: str | None, no_browser: bool) -> int:
    base = (server or os.environ.get("ARCHIVE_CONNECT_SERVER") or DEFAULT_SERVER).rstrip("/")
    status, data, _ = http_json("POST", f"{base}/connect/new", {}, timeout=15)
    if status != 200 or not isinstance(data, dict) or "code" not in data:
        raise ArchiveError(f"{base} did not start a pairing (HTTP {status}): {data}")
    pending = {"server": base, "code": data["code"], "secret": data["secret"],
               "created": time.time()}  # fmt: skip
    _write_json(home() / "pending.json", pending, private=True)
    link = f"{base}/connect?code={data['code']}"
    opened = False
    if not no_browser and not os.environ.get("SSH_CONNECTION"):
        try:
            opened = webbrowser.open(link)
        except Exception:
            opened = False
    print(f"Pairing code: {data['code']}")
    print(f"Link: {link}")
    print("Opened in your browser." if opened else "Open the link in a browser.")
    print("Then run: archive connect wait")
    return 0


def connect_wait(timeout: float) -> int:
    pending = _read_json(home() / "pending.json")
    if not pending:
        print("No pairing in progress: run `archive connect start` first.", file=sys.stderr)
        return 2
    base, code, secret = pending["server"], pending["code"], pending["secret"]
    hdr = {"X-Connect-Secret": secret}

    def report(ok: bool | None, message: str, url: str = "") -> None:
        try:
            http_json("POST", f"{base}/connect/s/{code}/result",
                      {"ok": ok, "message": message, "url": url}, hdr, 15)  # fmt: skip
        except ArchiveError:
            pass

    deadline = time.time() + timeout
    print(f"Waiting for a choice on the connect page (code {code})...", flush=True)
    while time.time() < deadline:
        try:
            status, data, _ = http_json("GET", f"{base}/connect/s/{code}/poll", None, hdr, 15)
        except ArchiveError:
            time.sleep(3)
            continue
        if status == 404:
            print("The pairing expired. Run /archive:connect again.", file=sys.stderr)
            (home() / "pending.json").unlink()
            return 1
        if status != 200 or not isinstance(data, dict):
            time.sleep(2)
            continue
        if data.get("state") == "working" and "token" in data:
            try:
                if data.get("mode") == "local":
                    print("Chosen: install locally.", flush=True)

                    def step(m: str) -> None:
                        print(m, flush=True)
                        report(None, m)

                    cfg = local_install(step)
                else:
                    print(f"Chosen: connect to {data.get('url')}", flush=True)
                    report(None, "Checking the URL and token...")
                    n = verify(data["url"], data["token"])
                    print(f"The server answered with {n} tools.", flush=True)
                    cfg = {"mode": "remote", "url": data["url"], "token": data["token"]}
                summary = finish_connect(cfg)
            except (ArchiveError, subprocess.CalledProcessError, OSError) as exc:
                msg = f"That did not work: {exc}"
                print(msg, flush=True)
                report(False, msg)
                continue
            report(True, f"{summary}. Go back to Claude Code and start a new session.", cfg["url"])
            (home() / "pending.json").unlink()
            print(summary)
            print("Start a new Claude Code session (or restart it) to load the Archive tools.")
            return 0
        time.sleep(2)
    print("Timed out waiting. Run `archive connect wait` again while the link is valid.")
    return 1


def cmd_status(a: argparse.Namespace) -> int:
    cfg = load_config()
    if not connected(cfg):
        print("Archive: not connected. Run /archive:connect.")
        return 1
    print(f"Archive: {cfg.get('mode', 'remote')} mode, {cfg['url']}")
    if cfg.get("mode") == "local":
        h = local_health(cfg)
        print("Local server: " + ("running" + ("" if h.get("ready") else " (loading the model)")
                                  if h else "not running"))  # fmt: skip
    try:
        n = len(Mcp(cfg["url"], cfg["token"], 15).tools())
        print(f"Server: OK, {n} tools.")
    except ArchiveError as exc:
        print(f"Server: {exc}")
        return 1
    exe = claude_cli()
    if exe:
        r = subprocess.run(
            [exe, "mcp", "get", MCP_NAME], capture_output=True, text=True, timeout=60
        )
        print(
            "Claude Code MCP entry: "
            + ("present" if r.returncode == 0 else "missing (run /archive:connect)")
        )
    flags = ", ".join(f"{k}={cfg.get(k)}" for k in ("recall", "block_local_memory", "stop_nudge"))
    print(f"Hooks: {flags}")
    return 0


def cmd_disconnect(a: argparse.Namespace) -> int:
    cfg = load_config()
    unregister_mcp()
    if cfg.get("mode") == "local":
        local_stop()
    try:
        config_path().unlink()
    except OSError:
        pass
    print("Disconnected. Local data (if any) is kept in " + str(local_dir() / "data"))
    return 0


def cmd_local(a: argparse.Namespace) -> int:
    cfg = load_config()
    if cfg.get("mode") != "local":
        print("Not in local mode.")
        return 1
    if a.action == "start":
        local_start(cfg)
        print("running")
    elif a.action == "stop":
        print("stopped" if local_stop() else "not running")
    else:
        h = local_health(cfg)
        print(json.dumps(h) if h else "not running")
    return 0


def cmd_set(a: argparse.Namespace) -> int:
    cfg = load_config()
    if a.key not in ("recall", "block_local_memory", "stop_nudge"):
        print("keys: recall, block_local_memory, stop_nudge", file=sys.stderr)
        return 2
    cfg[a.key] = a.value.lower() in ("1", "true", "on", "yes")
    _write_json(config_path(), cfg, private=True)
    print(f"{a.key} = {cfg[a.key]}")
    return 0


# ------------------------------------------------------------------- index
EXCLUDE_DIRS = {".git", ".hg", ".svn", "env", "venv", ".venv", "node_modules", "__pycache__",
                "build", "dist", ".tox", ".mypy_cache", ".pytest_cache", "site-packages",
                ".eggs", ".idea", ".vscode"}  # fmt: skip


def repo_root(path: Path) -> Path:
    start = path if path.is_dir() else path.parent
    for cand in (start, *start.parents):
        if (cand / ".git").exists():
            return cand
    return start


def python_files(root: Path, target: Path) -> Iterator[Path]:
    if target.is_file():
        if target.suffix == ".py":
            yield target
        return
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            if name.endswith(".py"):
                yield Path(dirpath) / name


def cmd_index(a: argparse.Namespace) -> int:
    target = Path(a.path).expanduser().resolve()
    if not target.exists():
        print(f"no such path: {target}", file=sys.stderr)
        return 2
    root = repo_root(target)
    repo = a.repo or root.name
    mcp = client(timeout=300)
    batch: list[dict[str, str]] = []
    size = files = 0

    def flush() -> None:
        nonlocal batch, size
        if batch:
            print(mcp.call("code_index_files", {"repo": repo, "files": batch}, 300), flush=True)
        batch, size = [], 0

    for f in python_files(root, target):
        try:
            src = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if len(src) > 400_000:
            continue
        if batch and (len(batch) >= 150 or size + len(src) > 2_000_000):
            flush()
        batch.append({"path": f.relative_to(root).as_posix(), "source": src})
        size += len(src)
        files += 1
    flush()
    print(f"sent {files} Python files of {repo}" if files else f"no Python files under {target}")
    return 0


# ------------------------------------------------------------------- files
MAX_FILE = 3_000_000  # bytes: base64 of it still fits the server's 4 MiB request


def cmd_add(a: argparse.Namespace) -> int:
    """Send files to the server's file memory (`file_add`), without the model reading them."""
    mcp = client(timeout=120)
    failed = 0
    for arg in a.paths:
        p = Path(arg).expanduser()
        try:
            data = p.read_bytes()
            if len(data) > MAX_FILE:
                raise ArchiveError(f"larger than {MAX_FILE // 1_000_000} MB")
            args = {"name": p.name, "content_base64": base64.b64encode(data).decode("ascii"),
                    "note": a.note or "", "date": a.date, "user": a.user}  # fmt: skip
            print(mcp.call("file_add", {k: v for k, v in args.items() if v}), flush=True)
        except (OSError, ArchiveError) as exc:
            print(f"{p}: {exc}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


# ------------------------------------------------------------------- hooks
PRIMER = """\
Archive is this environment's long-term memory (MCP server `archive`, tools mcp__archive__*). \
Use it instead of local memory files:
- Before relying on what you assume about the user, a project or a past decision, search \
Archive (ltm_search, then ltm_node).
- When you learn something durable (a decision and its reason, a preference, a fact about a \
project or person, a procedure that worked), save it with memory_remember, one idea per call; \
memory_revise when it changes. Never save secrets.
- Saved conversations and files are searched with chat_recall, not ltm_search.
- For multi-step work: task_start, step_focus / step_done, task_end.
- Do not write memory files under ~/.claude/projects/*/memory/; the plugin redirects those \
writes to Archive."""

NOT_CONNECTED = (
    "The Archive memory plugin is installed but not connected. Tell the user once, briefly: "
    "run /archive:connect (it takes under a minute). Until then, work normally."
)


def _hook_out(event: str, context: str = "", system: str = "", extra: dict | None = None) -> None:
    out: dict[str, Any] = dict(extra or {})
    if context:
        out["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": context}
    if system:
        out["systemMessage"] = system
    if out:
        sys.stdout.write(json.dumps(out))


def _hits(text: str, limit: int, width: int) -> list[tuple[str, str]]:
    """Parse ltm_search output into (id, one-line summary)."""
    out: list[tuple[str, str]] = []
    cur_id, cur = None, ""
    for line in text.splitlines():
        m = re.match(r"^\[(\w+)\] (.+?) \(id=([^)]+)\)\s*$", line)
        if m:
            if cur_id:
                out.append((cur_id, cur))
            cur_id, cur = m.group(3), f"[{m.group(1)}] {m.group(2)}:"
        elif cur_id and line.strip():
            cur += " " + line.strip()
    if cur_id:
        out.append((cur_id, cur))
    return [(i, s if len(s) <= width else s[: width - 1].rstrip() + "…") for i, s in out[:limit]]


def _recall_state(session: str) -> tuple[Path, set[str]]:
    d = home() / "recall"
    path = d / (hashlib.sha256(session.encode()).hexdigest()[:16] + ".json")
    return path, set(_read_json(path, []) or [])


def _project_query(cwd: str) -> str:
    p = Path(cwd or ".")
    root = repo_root(p) if p.exists() else p
    return f"{root.name} project" if root.name else ""


LATEST_URL = (
    "https://raw.githubusercontent.com/BL4z3es/Archive/main/plugin/.claude-plugin/plugin.json"
)
UPDATE_HINT = "claude plugin marketplace update archive && claude plugin update archive@archive"


def _version(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in v.strip().split("."))
    except ValueError:
        return (0,)


def update_notice(now: float | None = None) -> str:
    """A one-line notice when a newer plugin is published (checked at most once a day).
    Claude Code does not refresh third-party marketplaces by itself."""
    now = time.time() if now is None else now
    path = home() / "update-check.json"
    state = _read_json(path, {}) or {}
    last = state.get("checked")
    if last is None or now - float(last) > 24 * 3600:
        try:
            status, data, _ = http_json("GET", LATEST_URL, timeout=2)
            if status == 200 and isinstance(data, dict) and data.get("version"):
                state = {"checked": now, "latest": str(data["version"])}
            else:
                state = {**state, "checked": now}
        except ArchiveError:
            state = {**state, "checked": now}
        try:
            _write_json(path, state)
        except OSError:
            pass
    latest = str(state.get("latest") or "")
    if latest and _version(latest) > _version(VERSION):
        return f"Archive plugin {latest} is available (you have {VERSION}). Update: {UPDATE_HINT}, then restart Claude Code."
    return ""


CLOUD_PRIMER = (
    "Archive is this user's long-term memory. If Archive tools (ltm_search, memory_remember) "
    "are available, search them before you assume anything about the user or project, and save "
    "durable decisions and facts there. If they are not available, say so once."
)


def hook_session_start(data: dict[str, Any], cfg: dict[str, Any]) -> None:
    notice = update_notice()
    if not connected(cfg) and os.environ.get("CLAUDE_CODE_REMOTE") == "true":
        _hook_out("SessionStart", CLOUD_PRIMER, notice)
        return
    if not connected(cfg):
        msg = "Archive memory is installed but not connected: run /archive:connect"
        _hook_out("SessionStart", NOT_CONNECTED, "\n".join(x for x in (msg, notice) if x))
        return
    notes = []
    if cfg.get("mode") == "local" and not local_health(cfg, 0.8):
        try:
            local_start(cfg, wait=8)
        except ArchiveError as exc:
            notes.append(f"(The local Archive server is not running: {exc}.)")
    ctx = PRIMER
    query = _project_query(str(data.get("cwd", "")))
    if query:
        try:
            text = client(timeout=4).call("ltm_search", {"query": query, "k": 4}, 4)
            hits = _hits(text, 4, 260)
            if hits:
                path, seen = _recall_state(str(data.get("session_id", "")))
                seen.update(i for i, _ in hits)
                _write_json(path, sorted(seen))
                ctx += "\n\nArchive memory about this working directory:\n" + "\n".join(
                    f"- {s} (id {i})" for i, s in hits)  # fmt: skip
        except ArchiveError as exc:
            notes.append(f"(Archive did not answer: {exc}.)")
    _hook_out("SessionStart", "\n".join([ctx, *notes]), notice)


def hook_user_prompt(data: dict[str, Any], cfg: dict[str, Any]) -> None:
    prompt = str(data.get("prompt", "")).strip()
    if not connected(cfg) or not cfg.get("recall", True):
        return
    if len(prompt) < 12 or prompt.startswith(("/", "<")):
        return
    try:
        text = client(timeout=3).call("ltm_search", {"query": prompt[:500], "k": 5}, 3)
    except ArchiveError:
        return
    path, seen = _recall_state(str(data.get("session_id", "")))
    fresh = [(i, s) for i, s in _hits(text, 5, 240) if i not in seen][:3]
    if not fresh:
        return
    seen.update(i for i, _ in fresh)
    _write_json(path, sorted(seen))
    _hook_out("UserPromptSubmit", "Archive memory that may be relevant (ignore what is not; "
              "ltm_node <id> for details):\n" + "\n".join(f"- {s} (id {i})" for i, s in fresh))  # fmt: skip


def is_local_memory_path(path: str) -> bool:
    p = path.replace("\\", "/")
    projects = (_claude_dir() / "projects").as_posix().rstrip("/") + "/"
    return ("/.claude/projects/" in p or p.startswith(projects)) and "/memory/" in p


def hook_pre_tool(data: dict[str, Any], cfg: dict[str, Any]) -> None:
    if not connected(cfg) or not cfg.get("block_local_memory", True):
        return
    tin = data.get("tool_input") or {}
    path = str(tin.get("file_path") or tin.get("notebook_path") or "")
    if not is_local_memory_path(path):
        return
    reason = ("Archive is this environment's memory, so local memory files are not used. Save "
              "the same content with mcp__archive__memory_remember (one idea per call; "
              "memory_revise to change an existing node) instead of writing " + path + ".")  # fmt: skip
    _hook_out("PreToolUse", extra={"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": reason}})  # fmt: skip


def _turn_tools(transcript: str) -> list[str]:
    """Tool names the assistant used since the last real user prompt."""
    try:
        lines = Path(transcript).read_text(encoding="utf-8", errors="replace").splitlines()[-1500:]
    except OSError:
        return []
    names: list[str] = []
    for line in reversed(lines):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("isSidechain"):
            continue
        msg = d.get("message") or {}
        content = msg.get("content") if isinstance(msg, dict) else None
        real_prompt = isinstance(content, str) or (isinstance(content, list) and any(
            isinstance(c, dict) and c.get("type") == "text" for c in content))  # fmt: skip
        if d.get("type") == "user" and not d.get("isMeta") and real_prompt:
            break
        if d.get("type") == "assistant" and isinstance(content, list):
            names += [c.get("name", "") for c in content
                      if isinstance(c, dict) and c.get("type") == "tool_use"]  # fmt: skip
    return names


def hook_stop(data: dict[str, Any], cfg: dict[str, Any]) -> None:
    if data.get("stop_hook_active") or not connected(cfg) or not cfg.get("stop_nudge", True):
        return
    names = _turn_tools(str(data.get("transcript_path", "")))
    edits = sum(n in ("Edit", "Write", "MultiEdit", "NotebookEdit") for n in names)
    work = edits + sum(n == "Bash" for n in names) // 3
    wrote = any((m := TOOL_RE.match(n)) and m.group("tool") in WRITE_TOOLS for n in names)
    if work >= 3 and not wrote:
        sys.stdout.write(json.dumps({"decision": "block", "reason": (
            "Archive check (once per turn): if this turn produced something worth keeping "
            "(a decision and why, a fact about the user or project, a procedure that worked, "
            "a trap), save it now with mcp__archive__memory_remember, and code_memo for code you "
            "changed. If nothing is worth keeping, finish without saving.")}))  # fmt: skip


HOOKS = {
    "SessionStart": hook_session_start,
    "UserPromptSubmit": hook_user_prompt,
    "PreToolUse": hook_pre_tool,
    "Stop": hook_stop,
}


def cmd_hook(a: argparse.Namespace) -> int:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        fn = HOOKS.get(a.event)
        if fn is not None:
            fn(data if isinstance(data, dict) else {}, load_config())
    except Exception as exc:  # a hook must never break Claude Code
        sys.stderr.write(f"archive hook {a.event}: {exc}\n")
    return 0


# ------------------------------------------------------------------ import
SECRET_RES = [  # (pattern, keep group 1 as a prefix)
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|"
                r"github_pat_[A-Za-z0-9_]{20,}|xox[abpr]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|"
                r"AIza[0-9A-Za-z_-]{30,}|hf_[A-Za-z0-9]{20,}|btw_[A-Za-z0-9_-]{16,})"), False),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{20,}"), True),
    (re.compile(r"(?i)\b((?:api[_-]?key|token|secret|password|passwd|pwd)\s*[:=]\s*[\"']?)"
                r"[^\s\"']{6,}"), True),
    (re.compile(r"(?i)((?:sudo )?password is\s+)\S+"), True),
]  # fmt: skip


def redact(text: str) -> str:
    for rx, keep in SECRET_RES:
        text = rx.sub((lambda m: m.group(1) + "[REDACTED]") if keep else "[REDACTED]", text)
    return text


def _clip(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()


def _user_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(c.get("text", "") for c in content
                        if isinstance(c, dict) and c.get("type") == "text")  # fmt: skip
    return ""


def _clean_prompt(text: str) -> str:
    text = text.strip()
    args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
    name = re.search(r"<command-name>(.*?)</command-name>", text, re.S)
    if name:
        return f"{name.group(1).strip()} {args.group(1).strip() if args else ''}".strip()
    if text.startswith("<") or text.startswith("Caveat:"):
        return ""
    return re.sub(r"<system-reminder>.*?</system-reminder>", "", text, flags=re.S).strip()


def digest_session(path: Path) -> dict[str, Any] | None:
    title, cwd, branch, first, last = "", "", "", "", ""
    turns: list[list[str]] = []  # [prompt, last assistant text]
    files: list[str] = []
    cmds: list[str] = []
    try:
        fh = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return None
    with fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            t = d.get("type")
            if t == "custom-title":
                title = d.get("customTitle") or title
                continue
            if t not in ("user", "assistant") or d.get("isSidechain"):
                continue
            ts = str(d.get("timestamp", ""))[:10]
            first = first or ts
            last = ts or last
            cwd = cwd or d.get("cwd", "")
            branch = branch or d.get("gitBranch", "")
            msg = d.get("message") or {}
            content = msg.get("content") if isinstance(msg, dict) else None
            if t == "user":
                if (
                    d.get("isMeta")
                    or d.get("isCompactSummary")
                    or d.get("isVisibleInTranscriptOnly")
                ):
                    continue
                prompt = _clean_prompt(_user_text(content))
                if prompt:
                    turns.append([prompt, ""])
            elif isinstance(content, list):
                for c in content:
                    if not isinstance(c, dict):
                        continue
                    if c.get("type") == "text" and turns and c.get("text", "").strip():
                        turns[-1][1] = c["text"]
                    elif c.get("type") == "tool_use":
                        tin = c.get("input") or {}
                        if c.get("name") in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                            fp = str(tin.get("file_path") or tin.get("notebook_path") or "")
                            if fp and fp not in files:
                                files.append(fp)
                        elif c.get("name") == "Bash":
                            cmd = str(tin.get("command", "")).strip().split("\n")[0]
                            word = " ".join(cmd.split()[:2])
                            if word and word not in cmds:
                                cmds.append(word)
    if not turns:
        return None
    lines = [f"### Session {path.stem[:8]}" + (f" — {title}" if title else ""),
             f"{first}..{last} · cwd {cwd or '?'}" + (f" · branch {branch}" if branch else "")
             + f" · {len(turns)} prompts"]  # fmt: skip
    budget = 3600
    for prompt, answer in turns[:40]:
        lines.append(f"- USER: {_clip(redact(prompt), 450)}")
        if answer:
            lines.append(f"  RESULT: {_clip(redact(answer), 300)}")
        if sum(len(x) for x in lines) > budget:
            lines.append(f"- ... {len(turns)} prompts in all")
            break
    if files:
        lines.append("Files changed: " + ", ".join(_clip(f, 80) for f in files[:15]))
    if cmds:
        lines.append("Commands: " + ", ".join(cmds[:12]))
    return {"id": f"session:{path.stem}", "project": path.parent.name, "date": first,
            "text": "\n".join(lines)}  # fmt: skip


def _git(repo: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                           timeout=20)  # fmt: skip
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


SKIP_SCAN = {"node_modules", "Library", "AppData", ".cache", ".local", ".npm", ".cargo",
             ".rustup", "go", ".gradle", ".m2", "env", "venv", ".venv", "site-packages",
             "snap", ".Trash", "Applications", "Pictures", "Music", "Movies", "Videos"}  # fmt: skip


def find_repos(roots: Iterable[Path], depth: int) -> list[Path]:
    found: list[Path] = []
    for root in roots:
        root = root.expanduser()
        if not root.is_dir():
            continue
        base = len(root.parts)
        for dirpath, dirnames, _ in os.walk(root):
            here = Path(dirpath)
            if (here / ".git").exists():
                found.append(here)
                dirnames[:] = []
                continue
            if len(here.parts) - base >= depth:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames if d not in SKIP_SCAN and not d.startswith(".")]
    return sorted(set(found))


def digest_repo(repo: Path) -> dict[str, Any]:
    exts: dict[str, int] = {}
    n = 0
    for _dirpath, dirnames, filenames in os.walk(repo):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS and not d.startswith(".")]
        for f in filenames:
            ext = os.path.splitext(f)[1].lower()
            if ext:
                exts[ext] = exts.get(ext, 0) + 1
            n += 1
        if n > 8000:
            break
    top = ", ".join(f"{e} {c}" for e, c in sorted(exts.items(), key=lambda x: -x[1])[:6])
    readme = ""
    for name in ("README.md", "README.rst", "README.txt", "README", "CLAUDE.md", "AGENTS.md"):
        p = repo / name
        if p.is_file():
            try:
                readme = p.read_text(encoding="utf-8", errors="replace")[:1600]
            except OSError:
                pass
            break
    head = _git(repo, "rev-parse", "HEAD")
    lines = [f"### Repository {repo.name}", f"path {repo}",
             f"remote {_git(repo, 'remote', 'get-url', 'origin') or '-'}",
             f"branch {_git(repo, 'rev-parse', '--abbrev-ref', 'HEAD') or '-'} · "
             f"{_git(repo, 'rev-list', '--count', 'HEAD') or '?'} commits · last: "
             f"{_git(repo, 'log', '-1', '--format=%cs %s') or '-'}",
             f"files by type: {top or '-'}"]  # fmt: skip
    if readme:
        lines.append("README (start):\n" + redact(readme).strip())
    return {"id": f"repo:{repo}", "path": str(repo), "head": head, "python": exts.get(".py", 0),
            "text": "\n".join(lines)}  # fmt: skip


def memory_files(repos: list[Path]) -> list[dict[str, Any]]:
    cdir = _claude_dir()
    paths = [cdir / "CLAUDE.md", *sorted((cdir / "projects").glob("*/memory/*.md"))]
    for r in repos:
        paths += [r / "CLAUDE.md", r / "AGENTS.md", r / ".claude" / "CLAUDE.md"]
    out = []
    for p in paths:
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not text.strip():
            continue
        h = hashlib.sha256(text.encode()).hexdigest()[:16]
        out.append({"id": f"file:{p}", "hash": h,
                    "text": f"### {p}\n{redact(text).strip()[:6000]}"})  # fmt: skip
    return out


def claude_ai_export(path: Path) -> list[dict[str, Any]]:
    """Conversations from a claude.ai data export (conversations.json, or its folder/zip)."""
    import zipfile

    raw = None
    if path.is_dir():
        path = path / "conversations.json"
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.endswith("conversations.json"))
            raw = z.read(name).decode("utf-8")
    else:
        raw = path.read_text(encoding="utf-8")
    out = []
    for conv in json.loads(raw):
        msgs = conv.get("chat_messages") or []
        users = [m for m in msgs if m.get("sender") == "human"]
        if not users:
            continue
        lines = [f"### Chat — {conv.get('name') or 'untitled'}",
                 f"{str(conv.get('created_at', ''))[:10]} · {len(msgs)} messages"]  # fmt: skip
        for m in users[:14]:
            text = m.get("text") or _user_text(m.get("content"))
            lines.append(f"- USER: {_clip(redact(text), 400)}")
        ans = [m for m in msgs if m.get("sender") == "assistant"]
        if ans:
            text = ans[-1].get("text") or _user_text(ans[-1].get("content"))
            lines.append(f"  LAST ANSWER: {_clip(redact(text), 500)}")
        out.append({"id": f"chat:{conv.get('uuid')}", "date": str(conv.get("created_at", ""))[:10],
                    "text": "\n".join(lines)})  # fmt: skip
    return out


def _chunks(items: list[dict[str, Any]], limit: int) -> list[list[dict[str, Any]]]:
    out: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    size = 0
    for it in items:
        if cur and size + len(it["text"]) > limit:
            out.append(cur)
            cur, size = [], 0
        cur.append(it)
        size += len(it["text"])
    if cur:
        out.append(cur)
    return out


def _state_key(it: dict[str, Any]) -> str:
    return it.get("hash") or it.get("head") or it.get("mtime") or ""


def cmd_import(a: argparse.Namespace) -> int:
    state_path = home() / "import-state.json"
    state: dict[str, str] = _read_json(state_path, {}) or {}
    if a.action == "mark":
        manifest = _read_json(Path(a.manifest))
        if not manifest:
            print("no such manifest", file=sys.stderr)
            return 2
        chunks = set(a.chunks or [])
        n = 0
        for ch in manifest["chunks"]:
            if chunks and ch["file"] not in chunks and Path(ch["file"]).name not in chunks:
                continue
            for it in ch["items"]:
                state[it["id"]] = it["key"]
                n += 1
        _write_json(state_path, state)
        print(f"marked {n} items as imported")
        return 0

    out_dir = Path(a.out).expanduser() if a.out else (
        home() / "import" / datetime.now().strftime("%Y%m%d-%H%M%S"))  # fmt: skip
    out_dir.mkdir(parents=True, exist_ok=True)
    roots = [Path(r) for r in (a.roots or [str(Path.home())])]
    repos = find_repos(roots, a.depth)

    groups: dict[str, list[dict[str, Any]]] = {"memory": memory_files(repos), "repos": [],
                                               "sessions": [], "chats": []}  # fmt: skip
    for r in repos:
        it = digest_repo(r)
        groups["repos"].append(it)
    proj = _claude_dir() / "projects"
    for f in sorted(proj.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime):
        st = f.stat()
        key = f"{st.st_size}:{int(st.st_mtime)}"
        if not a.all and state.get(f"session:{f.stem}") == key:
            continue
        it = digest_session(f)
        if it:
            it["mtime"] = key
            groups["sessions"].append(it)
    if a.claude_export:
        groups["chats"] = claude_ai_export(Path(a.claude_export).expanduser())

    manifest: dict[str, Any] = {"created": datetime.now(timezone.utc).isoformat(),
                                "dir": str(out_dir), "chunks": [], "repos": []}  # fmt: skip
    totals = {}
    for group, items in groups.items():
        todo = [it for it in items if a.all or state.get(it["id"]) != _state_key(it)]
        totals[group] = (len(todo), len(items))
        if group == "sessions":
            todo.sort(key=lambda it: (it["project"], it["date"]))
        for i, chunk in enumerate(_chunks(todo, a.chunk_chars), 1):
            fname = out_dir / f"{group}-{i:03d}.md"
            fname.write_text("\n\n".join(it["text"] for it in chunk) + "\n", encoding="utf-8")
            manifest["chunks"].append({
                "file": str(fname), "group": group, "chars": fname.stat().st_size,
                "items": [{"id": it["id"], "key": _state_key(it)} for it in chunk]})  # fmt: skip
        if group == "repos":
            manifest["repos"] = [{"path": it["path"], "python_files": it["python"],
                                  "new": it in todo} for it in items]  # fmt: skip
    _write_json(out_dir / "manifest.json", manifest)
    print(f"manifest: {out_dir / 'manifest.json'}")
    for group, (todo, total) in totals.items():
        print(f"{group}: {todo} to import of {total} found")
    for ch in manifest["chunks"]:
        print(
            f"  {ch['file']}  ({ch['group']}, {len(ch['items'])} items, {ch['chars'] // 1000} KB)"
        )
    py = [r for r in manifest["repos"] if r["new"] and r["python_files"]]
    if py:
        print("Python repos to index (archive index PATH):")
        for r in py:
            print(f"  {r['path']}  ({r['python_files']} .py files)")
    return 0


# -------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="archive", description="Archive plugin client")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("connect")
    c.add_argument("action", nargs="?", choices=["start", "wait"])
    c.add_argument("--server")
    c.add_argument("--url")
    c.add_argument("--token")
    c.add_argument("--local", action="store_true")
    c.add_argument("--no-browser", action="store_true")
    c.add_argument("--timeout", type=float, default=540)
    c.set_defaults(fn=cmd_connect)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("disconnect").set_defaults(fn=cmd_disconnect)
    lc = sub.add_parser("local")
    lc.add_argument("action", choices=["start", "stop", "status"])
    lc.set_defaults(fn=cmd_local)
    st = sub.add_parser("set")
    st.add_argument("key")
    st.add_argument("value")
    st.set_defaults(fn=cmd_set)
    ix = sub.add_parser("index")
    ix.add_argument("path")
    ix.add_argument("--repo")
    ix.set_defaults(fn=cmd_index)
    ad = sub.add_parser("add", help="remember files (PDF, Word, text)")
    ad.add_argument("paths", nargs="+")
    ad.add_argument("--note", help="what the files are; helps to find them")
    ad.add_argument("--date", help="YYYY-MM-DD, default today")
    ad.add_argument("--user", help="a separate memory under this name")
    ad.set_defaults(fn=cmd_add)
    im = sub.add_parser("import")
    im.add_argument("action", choices=["scan", "mark"])
    im.add_argument("manifest", nargs="?")
    im.add_argument("--chunks", nargs="*")
    im.add_argument("--out")
    im.add_argument("--roots", nargs="*")
    im.add_argument("--depth", type=int, default=4)
    im.add_argument("--claude-export")
    im.add_argument("--chunk-chars", type=int, default=40_000)
    im.add_argument("--all", action="store_true", help="include what was imported before")
    im.set_defaults(fn=cmd_import)
    hk = sub.add_parser("hook")
    hk.add_argument("event")
    hk.set_defaults(fn=cmd_hook)
    a = ap.parse_args(argv)
    try:
        return int(a.fn(a) or 0)
    except ArchiveError as exc:
        print(f"archive: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
