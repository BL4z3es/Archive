"""The Claude Code plugin client against a real daemon (T-131, ADR-0020)."""

import importlib.util
import io
import json
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from archive.service.config import Settings
from archive.service.daemon import serve

ROOT = Path(__file__).resolve().parents[2]
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "archive_plugin", ROOT / "plugin/lib/archive_plugin.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setenv("ARCHIVE_CLIENT_HOME", str(tmp_path / "client"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    for name in ("SSH_CONNECTION", "CLAUDE_CODE_REMOTE", "ARCHIVE_CLIENT_URL"):
        monkeypatch.delenv(name, raising=False)
    registered = []
    monkeypatch.setattr(
        mod, "register_mcp", lambda url, token: registered.append(url) or (True, "ok")
    )
    mod.registered = registered
    return mod


@pytest.fixture
def daemon(tmp_path):
    settings = Settings(home=tmp_path / "home", embedder="hashing")
    box, ready = {}, threading.Event()

    def on_ready(server):
        box["server"] = server
        ready.set()

    t = threading.Thread(target=serve, args=(settings,), kwargs={"on_ready": on_ready}, daemon=True)
    t.start()
    assert ready.wait(10)
    server = box["server"]
    assert server.engine.ready.wait(30)
    yield f"http://127.0.0.1:{server.server_address[1]}", server.token
    server.shutdown()
    t.join(10)


def _req(method, url, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})  # fmt: skip
    try:
        with _OPENER.open(req, timeout=10) as r:
            raw, st, ctype = r.read(), r.status, r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raw, st, ctype = e.read(), e.code, e.headers.get("Content-Type", "")
    return st, (json.loads(raw) if "json" in ctype else raw.decode())


def _wait_state(base, code, state, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, s = _req("GET", f"{base}/connect/s/{code}")
        if s.get("state") == state:
            return s
        time.sleep(0.2)
    raise AssertionError(f"state never became {state}: {s}")


def test_connect_page_pairing_end_to_end(plugin, daemon, capsys):
    base, token = daemon
    st, page = _req("GET", f"{base}/connect?code=ABCD-EFGH")
    assert st == 200 and "Install locally" in page and "Connect to a server" in page
    assert plugin.connect_start(base, no_browser=True) == 0
    code = json.loads((Path(plugin.home()) / "pending.json").read_text())["code"]
    assert code in capsys.readouterr().out

    result = {}
    t = threading.Thread(target=lambda: result.setdefault("rc", plugin.connect_wait(30)))
    t.start()
    # a wrong token: the plugin reports it and the page can try again
    _req(
        "POST",
        f"{base}/connect/s/{code}/choose",
        {"mode": "remote", "url": f"{base}/mcp", "token": "nope"},
    )
    s = _wait_state(base, code, "waiting")
    assert "401" in s["message"]
    _req(
        "POST",
        f"{base}/connect/s/{code}/choose",
        {"mode": "remote", "url": f"{base}/mcp", "token": token},
    )
    s = _wait_state(base, code, "done")
    t.join(30)
    assert result["rc"] == 0
    cfg = plugin.load_config()
    assert cfg["url"] == f"{base}/mcp" and cfg["token"] == token and cfg["mode"] == "remote"
    assert plugin.registered == [f"{base}/mcp"]
    assert not (Path(plugin.home()) / "pending.json").exists()
    assert "token" not in s


def test_connect_rejects_a_server_that_is_not_archive(plugin, daemon):
    base, _ = daemon
    with pytest.raises(plugin.ArchiveError):
        plugin.verify(f"{base}/v1/health", "x")


def _hook(plugin, monkeypatch, capsys, event, data):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
    assert plugin.main(["hook", event]) == 0
    out = capsys.readouterr().out
    return json.loads(out) if out.strip() else None


def test_hooks(plugin, daemon, monkeypatch, capsys, tmp_path):
    base, token = daemon
    out = _hook(plugin, monkeypatch, capsys, "SessionStart", {"cwd": str(tmp_path)})
    assert "/archive:connect" in out["systemMessage"]
    assert (
        _hook(plugin, monkeypatch, capsys, "UserPromptSubmit", {"prompt": "what port does it use?"})
        is None
    )

    plugin.finish_connect(
        {"mode": "remote", "url": f"{base}/mcp", "token": token}, out=lambda m: None
    )
    mcp = plugin.client()
    mcp.call(
        "memory_remember",
        {
            "label": "Zephyr deploy port",
            "text": "Zephyr service listens on port 8123.",
            "kind": "fact",
        },
    )
    out = _hook(
        plugin,
        monkeypatch,
        capsys,
        "SessionStart",
        {"cwd": str(tmp_path / "zephyr"), "session_id": "s1"},
    )
    assert (
        "Archive is this environment's long-term memory"
        in out["hookSpecificOutput"]["additionalContext"]
    )
    out = _hook(
        plugin,
        monkeypatch,
        capsys,
        "UserPromptSubmit",
        {"prompt": "which port does the Zephyr service listen on?", "session_id": "s2"},
    )
    assert "Zephyr" in out["hookSpecificOutput"]["additionalContext"]
    again = _hook(
        plugin,
        monkeypatch,
        capsys,
        "UserPromptSubmit",
        {"prompt": "which port does the Zephyr service listen on?", "session_id": "s2"},
    )
    assert again is None  # already shown in this conversation

    mem = str(tmp_path / "claude/projects/-home-x/memory/note.md")
    out = _hook(
        plugin,
        monkeypatch,
        capsys,
        "PreToolUse",
        {"tool_name": "Write", "tool_input": {"file_path": mem}},
    )
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert (
        _hook(
            plugin,
            monkeypatch,
            capsys,
            "PreToolUse",
            {"tool_name": "Write", "tool_input": {"file_path": str(tmp_path / "a.py")}},
        )
        is None
    )

    tr = tmp_path / "t.jsonl"
    lines = [{"type": "user", "message": {"role": "user", "content": "fix it"}}]
    lines += [
        {
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {}}]},
        }
    ] * 3
    tr.write_text("\n".join(json.dumps(x) for x in lines))
    out = _hook(plugin, monkeypatch, capsys, "Stop", {"transcript_path": str(tr)})
    assert out["decision"] == "block"
    assert (
        _hook(
            plugin,
            monkeypatch,
            capsys,
            "Stop",
            {"transcript_path": str(tr), "stop_hook_active": True},
        )
        is None
    )
    lines.append(
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "name": "mcp__archive__memory_remember", "input": {}}
                ]
            },
        }
    )
    tr.write_text("\n".join(json.dumps(x) for x in lines))
    assert _hook(plugin, monkeypatch, capsys, "Stop", {"transcript_path": str(tr)}) is None


def test_cloud_session_without_client_config(plugin, monkeypatch, capsys):
    monkeypatch.setattr(plugin, "update_notice", lambda: "")
    monkeypatch.delenv("ARCHIVE_CLIENT_URL", raising=False)
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    out = _hook(plugin, monkeypatch, capsys, "SessionStart", {})
    assert "/archive:connect" not in json.dumps(out)
    monkeypatch.setenv("ARCHIVE_CLIENT_URL", "https://example.test/mcp")
    assert plugin.load_config()["url"] == "https://example.test/mcp"
    assert plugin.connected()


def test_plugin_is_accepted_by_claude_ai():
    assert not (ROOT / "plugin/bin").exists()
    mcp = json.loads((ROOT / "plugin/.mcp.json").read_text())
    assert "headers" not in mcp["mcpServers"]["archive"]


def test_hook_never_fails_on_bad_input(plugin, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("not json"))
    assert plugin.main(["hook", "Stop"]) == 0


def test_index_sends_python_files(plugin, daemon, tmp_path, capsys):
    base, token = daemon
    plugin.finish_connect(
        {"mode": "remote", "url": f"{base}/mcp", "token": token}, out=lambda m: None
    )
    repo = tmp_path / "Quill"
    (repo / ".git").mkdir(parents=True)
    (repo / "pkg").mkdir()
    (repo / "pkg/core.py").write_text(
        'def render_page(x):\n    """Render one page."""\n    return x\n'
    )
    (repo / "node_modules").mkdir()
    (repo / "node_modules/skip.py").write_text("def nope(): pass\n")
    assert plugin.main(["index", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "indexed 1 files of Quill" in out and "added 2" in out
    assert plugin.main(["index", str(repo)]) == 0
    assert "unchanged 2" in capsys.readouterr().out
    hit = plugin.client().call("ltm_node", {"node_id": "code:Quill:pkg/core.py:render_page"})
    assert "Render one page" in hit


def test_add_sends_files(plugin, daemon, tmp_path, capsys):
    base, token = daemon
    plugin.finish_connect(
        {"mode": "remote", "url": f"{base}/mcp", "token": token}, out=lambda m: None
    )
    capsys.readouterr()
    doc = tmp_path / "gezi planı.md"
    doc.write_text("Vapur saat dokuzda eski limandan kalkıyor.", encoding="utf-8")
    assert plugin.main(["add", str(doc), "--note", "gezi", "--date", "2026-09-01"]) == 0
    out = capsys.readouterr().out
    assert "gezi planı.md (2026-09-01, text), note: gezi: read" in out
    hit = plugin.client().call("chat_recall", {"question": "Vapur saat kaçta limandan kalkıyor?"})
    assert "dokuzda" in hit
    big = tmp_path / "big.txt"
    big.write_bytes(b"x" * (plugin.MAX_FILE + 1))
    assert plugin.main(["add", str(big), str(tmp_path / "none.txt"), str(doc)]) == 1
    cap = capsys.readouterr()
    assert "larger than 3 MB" in cap.err and "none.txt" in cap.err and "read" in cap.out


def test_the_largest_file_fits_a_request(plugin, daemon, tmp_path):
    from archive.service.daemon import MAX_BODY

    assert plugin.MAX_FILE * 4 // 3 + 4096 < MAX_BODY


def test_code_index_files_validates(plugin, daemon):
    base, token = daemon
    mcp = plugin.Mcp(f"{base}/mcp", token)
    for args in ({"repo": "../x", "files": [{"path": "a.py", "source": ""}]},
                 {"repo": "r", "files": [{"path": "../a.py", "source": ""}]},
                 {"repo": "r", "files": []}):  # fmt: skip
        with pytest.raises(plugin.ArchiveError):
            mcp.call("code_index_files", args)


def test_import_scan_and_mark(plugin, tmp_path, capsys):
    claude = tmp_path / "claude"
    mem = claude / "projects/-home-x/memory"
    mem.mkdir(parents=True)
    (mem / "user.md").write_text(
        "---\nname: user\n---\nUser deploys with token=supersecret123 on Fridays.\n"
    )
    sess = claude / "projects/-home-x/abc12345-0000.jsonl"
    sess.write_text("\n".join(json.dumps(x) for x in [
        {"type": "custom-title", "customTitle": "Fix deploy"},
        {"type": "user", "timestamp": "2026-12-01T10:00:00Z", "cwd": "/home/x/app",
         "message": {"role": "user", "content": "Why does the deploy fail? password is hunter22"}},
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Edit", "input": {"file_path": "/home/x/app/deploy.sh"}},
            {"type": "text", "text": "Fixed: the deploy script used the wrong port."}]}},
        {"type": "user", "isMeta": True,
         "message": {"role": "user", "content": "<system-reminder>x"}},
    ]))  # fmt: skip
    roots = tmp_path / "code"
    repo = roots / "app"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "README.md").write_text("# App\nA small app.\n")
    (repo / "main.py").write_text("print(1)\n")

    assert (
        plugin.main(["import", "scan", "--roots", str(roots), "--out", str(tmp_path / "out")]) == 0
    )
    out = capsys.readouterr().out
    assert (
        "memory: 1 to import" in out
        and "sessions: 1 to import" in out
        and "repos: 1 to import" in out
    )
    text = "".join(p.read_text() for p in (tmp_path / "out").glob("*.md"))
    assert (
        "Fix deploy" in text
        and "wrong port" in text
        and "deploy.sh" in text
        and "A small app" in text
    )
    assert "supersecret123" not in text and "hunter22" not in text
    assert "<system-reminder>" not in text
    manifest = str(tmp_path / "out/manifest.json")
    assert plugin.main(["import", "mark", manifest]) == 0
    capsys.readouterr()
    assert (
        plugin.main(["import", "scan", "--roots", str(roots), "--out", str(tmp_path / "out2")]) == 0
    )
    out = capsys.readouterr().out
    assert (
        "memory: 0 to import" in out
        and "sessions: 0 to import" in out
        and "repos: 0 to import" in out
    )


def _raw_server(reply: bytes, keep_open: bool):
    """A one-shot HTTP server that sends `reply` verbatim (mimics a broken middlebox)."""
    import socket

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def run():
        conn, _ = srv.accept()
        # Read the whole request: closing with unread bytes resets the connection on Windows
        got = b""
        while b"\r\n\r\n" not in got:
            got += conn.recv(65536)
        head, _, sent = got.partition(b"\r\n\r\n")
        length = sum(  # a GET has none
            int(ln.split(b":")[1])
            for ln in head.split(b"\r\n")
            if ln.lower().startswith(b"content-length:")
        )
        while len(sent) < length:
            sent += conn.recv(65536)
        conn.sendall(reply)
        if keep_open:
            time.sleep(5)
        conn.close()
        srv.close()

    threading.Thread(target=run, daemon=True).start()
    return f"http://127.0.0.1:{srv.getsockname()[1]}/mcp"


@pytest.mark.parametrize("keep_open", [False, True])
def test_http_reads_a_reply_mislabelled_as_chunked(plugin, keep_open):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"tools": [{"name": "x"}]}}).encode()
    head = (
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n"
    )
    url = _raw_server(head + body, keep_open)
    t0 = time.time()
    status, data, _ = plugin.http_json("POST", url, {"x": 1}, timeout=10)
    assert status == 200 and data["result"]["tools"][0]["name"] == "x"
    assert time.time() - t0 < 3  # stops at complete JSON, does not wait for the close


def test_http_still_decodes_real_chunking(plugin):
    body = b'{"ok": true, "n": 12345}'
    framed = b"%x\r\n%s\r\n%x\r\n%s\r\n0\r\n\r\n" % (10, body[:10], len(body) - 10, body[10:])
    head = (
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n"
    )
    _, data, _ = plugin.http_json("GET", _raw_server(head + framed, True), timeout=10)
    assert data == {"ok": True, "n": 12345}


def test_dechunk_leaves_plain_bodies_alone(plugin):
    assert plugin.dechunk(b'{"a":\r\n1}') == b'{"a":\r\n1}'
    assert plugin.dechunk(b"3\r\nabc\r\n0\r\n\r\n") == b"abc"


def test_update_notice_once_a_day(plugin, monkeypatch):
    calls = []

    def fake(method, url, body=None, headers=None, timeout=10.0):
        calls.append(url)
        return 200, {"version": "9.0.0"}, {}

    monkeypatch.setattr(plugin, "http_json", fake)
    note = plugin.update_notice(now=1000.0)
    assert "9.0.0 is available" in note and "claude plugin update archive@archive" in note
    assert plugin.update_notice(now=2000.0) == note and len(calls) == 1  # cached for a day
    monkeypatch.setattr(plugin, "VERSION", "9.0.0")
    assert plugin.update_notice(now=3000.0) == ""


def test_update_notice_survives_no_network(plugin, monkeypatch):
    def down(*a, **k):
        raise plugin.ArchiveError("offline")

    monkeypatch.setattr(plugin, "http_json", down)
    assert plugin.update_notice(now=1000.0) == ""
