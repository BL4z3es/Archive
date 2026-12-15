"""The daemon over real HTTP, its lock, restart, autostart and hook processes (ADR-0018)."""

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request

import pytest

from archive.service.client import ArchiveClient, DaemonUnavailable
from archive.service.config import Settings
from archive.service.daemon import serve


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
    return t, box["server"]


@pytest.fixture
def settings(tmp_path):
    return Settings(home=tmp_path / "home", embedder="hashing")


@pytest.fixture
def running(settings):
    t, server = _start(settings)
    client = ArchiveClient(settings, autostart=False)
    assert client.ensure()["ready"]
    yield client, server
    client.shutdown()
    t.join(10)


def test_health_tools_and_auth(running, settings):
    client, _ = running
    h = client.health()
    assert h["ready"] and h["embedder"].startswith("hashing") and h["pid"] == os.getpid()
    names = {t["function"]["name"] for t in client.tools()}
    assert {"ltm_search", "memory_remember", "code_index"} <= names
    info = json.loads(settings.info_path.read_text())
    if os.name != "nt":
        assert settings.info_path.stat().st_mode & 0o077 == 0
    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/v1/health")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with pytest.raises(urllib.error.HTTPError) as err:
        opener.open(req, timeout=5)
    assert err.value.code == 401
    with pytest.raises(DaemonUnavailable, match="404"):
        client.event("s", "nope")


def test_second_daemon_exits_and_concurrent_calls(running, settings):
    client, _ = running
    assert serve(settings) == 0  # lock held: returns at once
    errors = []

    def worker(i):
        s = client.session(f"agent-{i}")
        for j in range(15):
            out = s.call("memory_remember", label=f"fact {i}-{j}", text="parallel write")
            if not out.startswith("ok"):
                errors.append(out)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []
    assert "fact 3-14" in client.call("x", "ltm_search", {"query": "fact 3-14", "k": 1})
    assert client.health()["sessions"] == 5  # 4 writers + the search session "x"


def test_restart_restores_the_task(settings):
    t, _ = _start(settings)
    client = ArchiveClient(settings, autostart=False)
    s = client.session("agent")
    s.call("memory_remember", label="Lidar drift", text="2 cm per boot")
    s.call("task_start", title="Fix lidar drift", steps=["measure", "patch"])
    s.call("step_focus", step_id="s2")
    assert client.shutdown()
    t.join(10)
    assert not settings.info_path.exists()
    with pytest.raises(DaemonUnavailable):
        client.call("agent", "task_context", {})

    t, _ = _start(settings)
    out = client.call("agent", "task_context", {})
    assert "Fix lidar drift" in out and "[doing] patch (id=s2) <- focus" in out
    assert "Lidar drift" in out
    client.shutdown()
    t.join(10)


def _env(settings, **extra):
    env = {**os.environ, "ARCHIVE_HOME": str(settings.home), "ARCHIVE_EMBEDDER": "hashing"}
    env.pop("ARCHIVE_SESSION", None)
    env.update(extra)
    return env


def test_autostart_and_hook_processes(settings, tmp_path, monkeypatch):
    for k, v in _env(settings).items():
        monkeypatch.setenv(k, v)
    project = tmp_path / "proj"
    project.mkdir()
    env = _env(settings, CLAUDE_PROJECT_DIR=str(project))

    def hook(event, data):
        t0 = time.perf_counter()
        p = subprocess.run(
            [sys.executable, "-m", "archive", "hook", event],
            input=json.dumps(data), capture_output=True, text=True, env=env, timeout=30,
        )  # fmt: skip
        assert p.returncode == 0, p.stderr
        return p.stdout, time.perf_counter() - t0

    # daemon down: SessionStart answers with the guide at once and starts the daemon
    out, secs = hook("SessionStart", {"hook_event_name": "SessionStart", "source": "startup"})
    assert "Archive is your long-term memory" in out and secs < 5
    client = ArchiveClient(Settings.from_env())
    try:
        h = client.ensure()  # the spawned daemon
        assert h["ready"] and h["pid"] != os.getpid()
        key = f"claude-code:{project.resolve()}"
        client.call(key, "memory_remember", {"label": "Lidar drift", "text": "2 cm per boot"})
        client.call(key, "task_start", {"title": "Fix lidar drift"})
        # the hook's session (from CLAUDE_PROJECT_DIR) is the MCP connector's session
        out, _ = hook("UserPromptSubmit", {"prompt": "what next?", "cwd": str(project / "sub")})
        assert out == ""  # all memory already shown by task_start
        client.call(key, "step_add", {"text": "patch"})
        out, _ = hook("UserPromptSubmit", {"prompt": "and now?", "cwd": str(project)})
        ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        assert "[todo] patch (id=s1)" in ctx
        hook("Stop", {"hook_event_name": "Stop", "last_assistant_message": "Patched."})
        eps = client.call(key, "ltm_episodes", {"query": "patched"})
        assert "assistant: Patched." in eps
        hook("SessionEnd", {"reason": "other"})  # exit: saved, kept for --resume
        assert "Fix lidar drift" in client.call(key, "task_context", {})
        tasks = client.call(key, "ltm_search", {"query": "Fix lidar drift", "kinds": ["task"]})
        assert "[task] Fix lidar drift" in tasks
        hook("SessionEnd", {"reason": "clear"})  # /clear: closed
        assert client.call(key, "task_context", {}) == "no active task: call task_start"
    finally:
        client.shutdown()
    deadline = time.monotonic() + 10
    while settings.info_path.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    # daemon down: a prompt hook returns at once with no output and restarts the daemon
    out, secs = hook("UserPromptSubmit", {"prompt": "x"})
    assert out == "" and secs < 3
    restarted = ArchiveClient(Settings.from_env(), autostart=False)
    try:
        deadline = time.monotonic() + 30
        while restarted.health(timeout=0.5) is None and time.monotonic() < deadline:
            time.sleep(0.1)
        assert restarted.health(timeout=0.5) is not None
    finally:
        restarted.shutdown()
        deadline = time.monotonic() + 10
        while restarted.health(timeout=0.5) is not None and time.monotonic() < deadline:
            time.sleep(0.1)
    assert restarted.health(timeout=0.5) is None


def test_index_interleaves_and_edit_reindexes(running, tmp_path):
    client, server = running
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
        out = client.call("a", "code_index", {"path": str(repo)})
    finally:
        server.engine.run = real_run
    assert out.startswith("ok: indexed 30 files") and "added 330" in out
    assert len(steps) >= 6  # store work went through the worker in several steps
    # PostToolUse: an edit of an indexed file is re-indexed; others are ignored
    (repo / "m0.py").write_text("def f0_0(x):\n    return x * 2\n")
    assert client.event("a", "file_changed", {"path": str(repo / "m0.py")}) == ""
    node = client.call("a", "ltm_node", {"node_id": "code:repo:m0.py:f0_0"})
    assert "versions: 2" in node
    gone = client.call("a", "ltm_node", {"node_id": "code:repo:m0.py:f0_1"})
    assert "versions: 2" in gone  # marked removed, never deleted
    other = tmp_path / "plain.py"
    other.write_text("def g():\n    pass\n")
    client.event("a", "file_changed", {"path": str(other)})
    assert client.call(
        "a", "ltm_node", {"node_id": "code:" + tmp_path.name + ":plain.py:g"}
    ).startswith("not found")


def test_hosted_daemon_and_remote_client(tmp_path):
    """ARCHIVE_PORT/ARCHIVE_TOKEN on the daemon, ARCHIVE_URL/ARCHIVE_TOKEN on the client."""
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    hosted = Settings(home=tmp_path / "srv", embedder="hashing", token="fixed-token", port=port)
    t, server = _start(hosted)
    assert server.server_address[1] == port and server.token == "fixed-token"
    try:
        remote = Settings(
            home=tmp_path / "client", url=f"http://127.0.0.1:{port}", token="fixed-token"
        )
        client = ArchiveClient(remote)  # autostart requested, but a remote client never spawns
        assert client.autostart is False
        assert client.ensure()["ready"]
        assert "memory_remember" in {f["function"]["name"] for f in client.tools()}
        assert not client.call("s1", "memory_remember", {"label": "x", "text": "y"}).startswith(
            "error:"
        )
        assert client.shutdown() is False  # clients never stop a hosted daemon
        assert not (tmp_path / "client").exists()  # nothing local: no daemon.json, no spawn
        wrong = ArchiveClient(Settings(home=tmp_path / "c2", url=remote.url, token="nope"))
        assert wrong.health() is None
        with pytest.raises(DaemonUnavailable, match="403"):
            client._request("POST", "/v1/shutdown", {})
        assert client.health() is not None
    finally:
        server.shutdown()
        t.join(10)


def test_remote_settings_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ARCHIVE_HOME", str(tmp_path))
    monkeypatch.setenv("ARCHIVE_URL", "https://mcp.example.com/archive/")
    monkeypatch.setenv("ARCHIVE_TOKEN", " t0k ")
    monkeypatch.setenv("ARCHIVE_PORT", "8042")
    s = Settings.from_env()
    assert (s.url, s.token, s.port) == ("https://mcp.example.com/archive", "t0k", 8042)
    assert s.remote
    monkeypatch.delenv("ARCHIVE_URL")
    assert Settings.from_env().remote is False
