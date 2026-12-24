"""The numbers for Remote Manager over real HTTP: who gets them, and what is in them (ADR-0028)."""

import http.client
import json
import threading
import tomllib
from pathlib import Path

import pytest

from archive.service import dashboard
from archive.service.clients import ClientFile, token_hash
from archive.service.config import Settings
from archive.service.daemon import serve

MAIN = "main-token"
FROM_RM = {"X-RM-App": "archive"}


class Service:
    def __init__(self, server, home):
        self.server, self.port, self.home = server, server.server_address[1], home

    def http(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            c.request(method, path, body, headers or {})
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            c.close()

    def call(self, token, tool, **args):
        msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": tool, "arguments": args}}  # fmt: skip
        auth = {"Authorization": f"Bearer {token}"}
        status, data = self.http("POST", "/mcp", json.dumps(msg), auth)
        assert status == 200, data
        text = json.loads(data)["result"]["content"][0]["text"]
        assert not text.startswith("error"), text

    def widgets(self):
        status, data = self.http("GET", "/rm/widgets", headers=FROM_RM)
        assert status == 200, data
        return json.loads(data)["widgets"]


@pytest.fixture
def svc(tmp_path):
    settings = Settings(home=tmp_path / "home", embedder="hashing", token=MAIN)
    box, ready = {}, threading.Event()

    def on_ready(server):
        box["server"] = server
        ready.set()

    t = threading.Thread(target=serve, args=(settings,), kwargs={"on_ready": on_ready}, daemon=True)
    t.start()
    assert ready.wait(10)
    assert box["server"].engine.ready.wait(30)
    yield Service(box["server"], settings.home)
    box["server"].shutdown()
    t.join(10)


def titled(widgets, title):
    return next(w for w in widgets if w.get("title") == title)


def stat(widget, label):
    return next(item for item in widget["items"] if item["label"] == label)


def add_client(svc, name, token):
    row = {"token_sha256": token_hash(token), "read": True, "write": True, "users": "*"}
    ClientFile(svc.home / "clients.json").save({name: row})


@pytest.mark.parametrize("path", ["/rm/widgets", "/rm/health"])
def test_only_remote_manager_on_this_machine_gets_the_numbers(svc, path):
    assert svc.http("GET", path, headers=FROM_RM)[0] == 200
    assert svc.http("GET", path)[0] == 401
    through_proxy = {**FROM_RM, "X-Forwarded-For": "203.0.113.7"}
    assert svc.http("GET", path, headers=through_proxy)[0] == 401


def test_the_dashboard_counts_the_memory(svc):
    svc.call(MAIN, "memory_remember", label="Deploy", text="run deploy.sh")
    svc.call(MAIN, "memory_remember", label="Port", text="Archive listens on 8042")
    widgets = svc.widgets()

    memory = titled(widgets, "Memory")
    assert stat(memory, "Nodes")["value"] == 2
    assert stat(memory, "Last write")["value"] == "just now"
    points = next(w for w in widgets if w["type"] == "chart")["series"][0]["points"]
    assert (len(points), points[-1], sum(points)) == (dashboard.DAYS, 2, 2)
    assert stat(titled(widgets, "Size"), "Knowledge graph")["value"] != "0 B"
    assert widgets[0]["state"] == "ok"


def test_the_dashboard_shows_what_each_client_wrote(svc):
    add_client(svc, "laptop", "laptop-token")
    svc.call("laptop-token", "memory_remember", label="Deploy", text="run deploy.sh")
    rows = {row[0]: row for row in titled(svc.widgets(), "Clients")["rows"]}
    assert rows["laptop"] == ["laptop", "read, write, all chats", 1, "just now"]
    assert rows["owner"][1:] == ["everything", 0, "never"]

    ClientFile(svc.home / "clients.json").save({})
    rows = {row[0]: row for row in titled(svc.widgets(), "Clients")["rows"]}
    assert rows["laptop"][1] == "removed"


def test_the_dashboard_counts_conversations_without_their_users(svc):
    turns = [{"speaker": "Ayşe", "text": "The secret garden opens at nine"}]
    svc.call(MAIN, "chat_save", turns=turns, user="private-person")
    svc.call(MAIN, "memory_remember", label="Hidden label", text="hidden text")
    widgets = svc.widgets()
    assert stat(titled(widgets, "Memory"), "Conversations")["value"] == 1
    everything = json.dumps(widgets, ensure_ascii=False)
    for word in ("private-person", "Ayşe", "garden", "Hidden label", "hidden text"):
        assert word not in everything


def test_a_failed_start_is_shown_and_fails_the_health_check(svc):
    svc.server.engine.error = "EmbedderMismatch: other model"
    status, data = svc.http("GET", "/rm/health", headers=FROM_RM)
    assert (status, json.loads(data)["state"]) == (503, "bad")
    assert "EmbedderMismatch" in svc.widgets()[0]["text"]


def test_a_missing_memory_file_is_not_an_error(tmp_path):
    state = {"ready": False, "error": None, "version": "0", "embedder": None, "sessions": 0}
    started = dashboard.datetime.now(dashboard.UTC)
    doc = dashboard.widgets(Settings(home=tmp_path), **state, started=started)
    assert doc["widgets"][0]["state"] == "warn"
    assert {"type": "text", "text": "There is no memory file yet."} in doc["widgets"]


def test_the_manifest_names_routes_that_exist(svc):
    path = Path(__file__).parents[2] / "deploy" / "rm-app.toml"
    manifest = tomllib.loads(path.read_text(encoding="utf-8"))
    pages = [manifest["health"]["path"]]
    pages += [tab["widgets_url"] for tab in manifest["tabs"] if "widgets_url" in tab]
    assert pages == ["/rm/health", "/rm/widgets"]
    for page in pages:
        assert svc.http("GET", page, headers=FROM_RM)[0] == 200
