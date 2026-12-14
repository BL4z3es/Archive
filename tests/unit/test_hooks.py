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
    assert _run("Stop", {"last_assistant_message": "done"}, c) == ""
    assert c.events[0][1:] == ("response", {"max_chars": hooks.MAX_CHARS, "text": "done"})
    assert _run("Stop", {"stop_hook_active": True}, c) == "" and len(c.events) == 1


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
    monkeypatch.setenv("ARCHIVE_HOME", str(tmp_path))
    out = io.StringIO()
    assert hooks.run("UserPromptSubmit", io.StringIO("{not json"), out) == 0
    assert hooks.run("UserPromptSubmit", io.StringIO("[1]"), out) == 0
    assert hooks.run("UserPromptSubmit", io.StringIO('{"prompt": "x"}'), out) == 0
    assert out.getvalue() == ""
