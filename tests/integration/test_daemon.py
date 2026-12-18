"""The service over real HTTP: health, auth, lock, restart, code_index (ADR-0018, ADR-0019)."""

import json
import os
import socket
import threading
import urllib.error
import urllib.request

import pytest

from archive.service.config import Settings
from archive.service.daemon import serve

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _start(settings):
    """Run serve() in a thread; return (thread, server) once it listens."""
    box = {}
    ready = threading.Event()

    def on_ready(server):
        box["server"] = server
        ready.set()

    t = threading.Thread(target=serve, args=(settings,), kwargs={"on_ready": on_ready}, daemon=True)
    t.start()
    assert ready.wait(10)
    server = box["server"]
    server.engine.ready.wait(30)
    return t, server


class Mcp:
    """A minimal MCP client: one tools/call per method call, one MCP session per key."""

    def __init__(self, server):
        self.url = f"http://127.0.0.1:{server.server_address[1]}"
        self.token = server.token

    def get(self, path, token=None):
        h = {"Authorization": f"Bearer {token or self.token}"}
        req = urllib.request.Request(self.url + path, headers=h)
        with _OPENER.open(req, timeout=10) as resp:
            return json.loads(resp.read())

    def call(self, session, tool, args=None):
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": tool, "arguments": args or {}}}  # fmt: skip
        req = urllib.request.Request(
            self.url + "/mcp", data=json.dumps(body).encode(), method="POST",
            headers={"Authorization": f"Bearer {self.token}", "Mcp-Session-Id": session,
                     "Content-Type": "application/json"},
        )  # fmt: skip
        with _OPENER.open(req, timeout=60) as resp:
            return json.loads(resp.read())["result"]["content"][0]["text"]


@pytest.fixture
def settings(tmp_path):
    return Settings(home=tmp_path / "home", embedder="hashing")


@pytest.fixture
def running(settings):
    t, server = _start(settings)
    yield Mcp(server), server
    server.shutdown()
    t.join(10)


def test_health_and_auth(running, settings):
    mcp, _ = running
    h = mcp.get("/v1/health")
    assert h["ready"] and h["embedder"].startswith("hashing") and h["pid"] == os.getpid()
    info = json.loads(settings.info_path.read_text())
    assert info["token"] == mcp.token
    if os.name != "nt":
        assert settings.info_path.stat().st_mode & 0o077 == 0
    with pytest.raises(urllib.error.HTTPError) as err:
        mcp.get("/v1/health", token="wrong")
    assert err.value.code == 401
    # the old client API is gone
    for path in ("/v1/tools", "/v1/call"):
        with pytest.raises(urllib.error.HTTPError) as err:
            mcp.get(path)
        assert err.value.code == 404


def test_second_daemon_exits_and_concurrent_calls(running, settings):
    mcp, _ = running
    assert serve(settings) == 0  # lock held: returns at once
    errors = []

    def worker(i):
        for j in range(15):
            out = mcp.call(f"agent-{i}", "memory_remember",
                           {"label": f"fact {i}-{j}", "text": "parallel write"})  # fmt: skip
            if not out.startswith("ok"):
                errors.append(out)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []
    assert "fact 3-14" in mcp.call("x", "ltm_search", {"query": "fact 3-14", "k": 1})
    assert mcp.get("/v1/health")["sessions"] == 5  # 4 writers + the search session "x"


def test_restart_restores_the_task(settings):
    t, server = _start(settings)
    mcp = Mcp(server)
    mcp.call("agent", "memory_remember", {"label": "Lidar drift", "text": "2 cm per boot"})
    mcp.call("agent", "task_start", {"title": "Fix lidar drift", "steps": ["measure", "patch"]})
    mcp.call("agent", "step_focus", {"step_id": "s2"})
    server.shutdown()
    t.join(10)
    assert not settings.info_path.exists()

    t, server = _start(settings)
    out = Mcp(server).call("agent", "task_context")
    assert "Fix lidar drift" in out and "[doing] patch (id=s2) <- focus" in out
    assert "Lidar drift" in out
    server.shutdown()
    t.join(10)


def test_index_interleaves(running, tmp_path):
    mcp, server = running
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    for i in range(30):
        body = "".join(f"def f{i}_{j}(x):\n    return x + {j}\n\n" for j in range(10))
        (repo / f"m{i}.py").write_text(body)
    steps = []
    real_run = server.engine.run

    def counting_run(fn):
        steps.append(1)
        return real_run(fn)

    server.engine.run = counting_run
    try:
        out = mcp.call("a", "code_index", {"path": str(repo)})
    finally:
        server.engine.run = real_run
    assert out.startswith("ok: indexed 30 files") and "added 330" in out
    assert len(steps) >= 6  # store work went through the worker in several steps


def test_hosted_fixed_port_and_token(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    hosted = Settings(home=tmp_path / "srv", embedder="hashing", token="fixed-token", port=port)
    t, server = _start(hosted)
    try:
        assert server.server_address[1] == port and server.token == "fixed-token"
        mcp = Mcp(server)
        assert mcp.call("s1", "memory_remember", {"label": "x", "text": "y"}).startswith("ok")
    finally:
        server.shutdown()
        t.join(10)


def test_settings_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ARCHIVE_HOME", str(tmp_path))
    monkeypatch.setenv("ARCHIVE_EMBEDDER", "hashing")
    monkeypatch.setenv("ARCHIVE_TOKEN", " t0k ")
    monkeypatch.setenv("ARCHIVE_PORT", "8042")
    s = Settings.from_env()
    assert (s.home, s.embedder, s.profile) == (tmp_path, "hashing", "small-8k")
    assert (s.token, s.port) == ("t0k", 8042)
    assert s.db_path == tmp_path / "memory.sqlite3"
