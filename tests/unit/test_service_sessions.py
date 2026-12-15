"""Session snapshots, restore, and session keys (ADR-0018, T-126)."""

import pytest

from archive.embed import get_embedder
from archive.ltm.sqlite_store import SQLiteLTM
from archive.service.agent_tools import AgentTools
from archive.service.config import Settings, session_file, session_key
from archive.service.sessions import SessionRegistry, resolve_profile


def _registry(tmp_path, clock):
    emb = get_embedder("hashing")
    store = SQLiteLTM(tmp_path / "memory.sqlite3", emb.embedder_id, clock=clock)
    return SessionRegistry(store, emb, Settings(home=tmp_path), clock=clock)


def test_restore_after_restart(tmp_path, clock):
    reg = _registry(tmp_path, clock)
    t = AgentTools(reg.get("k"), on_change=reg.save)
    nid = t.call("memory_remember", {"label": "Lidar drift", "text": "2 cm per boot"}).split()[3]
    t.call("task_start", {"title": "Fix lidar drift", "steps": ["measure", "patch"]})
    t.call("step_focus", {"step_id": "s1"})
    t.call("task_note", {"text": "use the flat floor"})
    t.call("limbo_pin", {"node_id": nid})
    before = t.ms.stm.render()
    shown = set(t.s.shown)
    assert session_file(reg.settings, "k").exists()
    reg.store.close()

    reg2 = _registry(tmp_path, clock)
    s2 = reg2.get("k")
    assert s2.ms.stm.render() == before
    assert nid in s2.ms.limbo.pinned and nid in s2.ms.limbo.node_ids
    assert s2.shown == shown
    reg2.store.close()


def test_corrupt_snapshot_starts_empty(tmp_path, clock):
    reg = _registry(tmp_path, clock)
    path = session_file(reg.settings, "k")
    path.parent.mkdir(parents=True)
    path.write_text("{broken", encoding="utf-8")
    assert reg.get("k").ms.stm.task is None
    reg.store.close()


def test_resolve_profile():
    assert resolve_profile("small-8k").context_window == 8192
    assert resolve_profile("200000").context_window == 200000
    with pytest.raises(ValueError):
        resolve_profile("huge")


def test_session_key_precedence(monkeypatch, tmp_path):
    monkeypatch.delenv("ARCHIVE_SESSION", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    assert session_key("cursor", tmp_path) == f"cursor:{tmp_path.resolve()}"
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    sub = tmp_path / "sub"
    sub.mkdir()
    # Claude Code: hooks (cwd may move) and the MCP server agree on the project root
    assert session_key("claude-code", sub) == f"claude-code:{tmp_path.resolve()}"
    assert session_key("cursor", sub) == f"cursor:{sub.resolve()}"
    monkeypatch.setenv("ARCHIVE_SESSION", "fixed")
    assert session_key("claude-code", sub) == "fixed"


def test_settings_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ARCHIVE_HOME", str(tmp_path))
    monkeypatch.setenv("ARCHIVE_EMBEDDER", "hashing")
    monkeypatch.setenv("ARCHIVE_LOG_TURNS", "off")
    s = Settings.from_env()
    assert (s.home, s.embedder, s.log_turns, s.profile) == (tmp_path, "hashing", False, "small-8k")
    assert s.db_path == tmp_path / "memory.sqlite3"


def test_client_restarts_a_daemon_with_older_code(monkeypatch, tmp_path):
    from archive.service import client as client_mod

    c = client_mod.ArchiveClient(Settings(home=tmp_path))
    calls = []
    monkeypatch.setattr(c, "shutdown", lambda: calls.append("stop") or True)
    monkeypatch.setattr(c, "health", lambda timeout=2.0: None)
    assert c._stale({"build": 1}) is True and calls == ["stop"]
    assert c._stale({"build": 1}) is False  # checked once per client
    fresh = client_mod.ArchiveClient(Settings(home=tmp_path))
    assert fresh._stale({"build": client_mod.build_id()}) is False
