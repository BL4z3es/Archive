"""Claude Code hook adapter (ADR-0018, T-127). The daemon is faked here."""

import io
import json

from archive.service import hooks
from archive.service.guide import GUIDE


class FakeClient:
    def __init__(self, health=None, reply="CTX"):
        self._health = health
        self.reply = reply
        self.autostart = True
        self.spawned = 0
        self.events = []

    def health(self, timeout=2.0):
        return self._health

    def spawn(self):
        self.spawned += 1

    def _stale(self, health):
        return bool(health and health.get("old"))

    def event(self, session, name, payload, timeout=None):
        self.events.append((session, name, payload))
        return self.reply


def _run(event, data, client):
    out = io.StringIO()
    hooks.handle(event, data, client, out)
    return out.getvalue()


def test_prompt_injects_context(monkeypatch):
    monkeypatch.setenv("ARCHIVE_SESSION", "s1")
    c = FakeClient({"ready": True})
    out = json.loads(_run("UserPromptSubmit", {"prompt": "fix it", "cwd": "/x"}, c))
    assert out == {
        "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "CTX"}
    }
    assert c.events == [("s1", "prompt", {"max_chars": hooks.MAX_CHARS, "prompt": "fix it"})]


def test_stop_logs_reply_and_prints_nothing(monkeypatch):
    monkeypatch.setenv("ARCHIVE_SESSION", "s1")
    c = FakeClient({"ready": True})
    c.reply = ""
    assert _run("Stop", {"last_assistant_message": "done"}, c) == ""
    assert c.events[0][1:] == (
        "response",
        {"max_chars": hooks.MAX_CHARS, "text": "done", "nudge": True},
    )
    _run("Stop", {"stop_hook_active": True, "last_assistant_message": "saved"}, c)
    assert c.events[1][2]["nudge"] is False  # second stop: logged, never asked again


def test_stop_check_blocks_once():
    c = FakeClient({"ready": True}, reply="Archive memory check: save it")
    out = json.loads(_run("Stop", {"last_assistant_message": "done"}, c))
    assert out == {"decision": "block", "reason": "Archive memory check: save it"}


def test_event_name_from_input_and_unknown_events():
    c = FakeClient({"ready": True})
    out = _run("", {"hook_event_name": "SessionEnd"}, c)
    assert out == "" and c.events[0][1] == "session_end"
    assert _run("PreToolUse", {}, c) == "" and len(c.events) == 1


def test_daemon_down_session_start_spawns_and_guides():
    c = FakeClient(None)
    out = json.loads(_run("SessionStart", {"source": "startup"}, c))
    assert out["hookSpecificOutput"]["additionalContext"] == GUIDE
    assert c.spawned == 1 and c.events == []
    assert _run("UserPromptSubmit", {"prompt": "x"}, c) == ""


def test_daemon_loading_does_not_spawn_again():
    c = FakeClient({"ready": False})
    _run("SessionStart", {"source": "startup"}, c)
    assert c.spawned == 0


def test_run_never_fails(monkeypatch, tmp_path):
    from archive.service.client import ArchiveClient

    monkeypatch.setenv("ARCHIVE_HOME", str(tmp_path))
    monkeypatch.setattr(ArchiveClient, "spawn", lambda self: None)  # no real daemon
    out = io.StringIO()
    assert hooks.run("UserPromptSubmit", io.StringIO("{not json"), out) == 0
    assert hooks.run("UserPromptSubmit", io.StringIO("[1]"), out) == 0
    assert hooks.run("UserPromptSubmit", io.StringIO('{"prompt": "x"}'), out) == 0
    assert out.getvalue() == ""


def test_claude_key_per_session_and_subagent(monkeypatch):
    monkeypatch.delenv("ARCHIVE_SESSION", raising=False)
    assert hooks.claude_key({"session_id": "abc"}) == "claude-code:abc"
    assert hooks.claude_key({"session_id": "abc", "agent_id": "a1"}) == "claude-code:abc/agent:a1"
    monkeypatch.setenv("ARCHIVE_SESSION", "fallback")
    assert hooks.claude_key({}) == "fallback"  # no session id: the project rule


def test_pretooluse_tags_archive_calls_without_daemon():
    c = FakeClient(None)
    data = {
        "session_id": "abc",
        "agent_id": "a1",
        "tool_name": "mcp__plugin_archive_archive__task_start",
        "tool_input": {"title": "Sub task"},
    }
    out = json.loads(_run("PreToolUse", data, c))["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse" and "permissionDecision" not in out
    assert out["updatedInput"] == {
        "title": "Sub task",
        "_archive_session": "claude-code:abc/agent:a1",
    }
    assert c.events == [] and c.spawned == 0
    assert _run("PreToolUse", {**data, "tool_name": "Bash"}, c) == ""
    assert _run("PreToolUse", {**data, "tool_input": "x"}, c) == ""


def test_subagent_stop_ends_only_the_subagent_task():
    c = FakeClient({"ready": True})
    assert _run("SubagentStop", {"session_id": "abc", "agent_id": "a1"}, c) == ""
    assert c.events == [
        (
            "claude-code:abc/agent:a1",
            "session_end",
            {"max_chars": hooks.MAX_CHARS, "reason": "subagent_stop"},
        )
    ]
    _run("SubagentStop", {"session_id": "abc"}, c)  # no agent id: never end the main task
    assert len(c.events) == 1
    _run("UserPromptSubmit", {"session_id": "abc", "prompt": "hi"}, c)
    assert c.events[-1][0] == "claude-code:abc"


def test_session_end_passes_reason_and_prompt_respawns():
    c = FakeClient({"ready": True})
    _run("SessionEnd", {"session_id": "abc", "reason": "prompt_input_exit"}, c)
    assert c.events[-1][2]["reason"] == "prompt_input_exit"
    down = FakeClient(None)
    assert _run("UserPromptSubmit", {"prompt": "x"}, down) == "" and down.spawned == 1
    assert _run("Stop", {"last_assistant_message": "x"}, down) == "" and down.spawned == 1


def test_session_start_restarts_a_daemon_with_old_code():
    c = FakeClient({"ready": True, "old": True})
    out = json.loads(_run("SessionStart", {"session_id": "abc"}, c))
    assert out["hookSpecificOutput"]["additionalContext"] == GUIDE
    assert c.spawned == 1 and c.events == []


def test_post_tool_use_sends_edited_paths():
    c = FakeClient({"ready": True})
    _run("PostToolUse", {"session_id": "abc", "tool_input": {"file_path": "/r/a.py"}}, c)
    assert c.events[-1][1:] == ("file_changed", {"max_chars": hooks.MAX_CHARS, "path": "/r/a.py"})
    _run("PostToolUse", {"session_id": "abc", "tool_input": {"file_path": "/r/a.md"}}, c)
    assert c.events[-1][2]["path"] == "/r/a.md"  # every edit counts for the turn check
    _run("PostToolUse", {"session_id": "abc", "tool_input": "x"}, c)
    assert len(c.events) == 2
