"""Hermes and OpenClaw adapters against a real daemon (ADR-0018, T-128).

Hermes is not installed here: a stand-in `agent.memory_provider` module with the
base-class signatures read from Hermes main (2026-12-14) is injected. OpenClaw is
not installed either (it needs Node 24+): a Node harness drives the plugin with a
fake `api` object.
"""

import abc
import json
import os
import shutil
import subprocess
import sys
import threading
import types
from pathlib import Path

import pytest

from archive.service.client import ArchiveClient
from archive.service.config import Settings
from archive.service.daemon import Engine, serve

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    settings = Settings(home=tmp_path / "home", embedder="hashing")
    monkeypatch.setenv("ARCHIVE_HOME", str(settings.home))
    ready = threading.Event()
    t = threading.Thread(target=serve, args=(settings,),
                         kwargs={"on_ready": lambda s: ready.set()}, daemon=True)  # fmt: skip
    t.start()
    assert ready.wait(10)
    client = ArchiveClient(settings, autostart=False)
    client.ensure()
    yield client
    client.shutdown()
    t.join(10)


@pytest.fixture
def hermes_base(monkeypatch):
    class MemoryProvider(abc.ABC):
        @property
        @abc.abstractmethod
        def name(self) -> str: ...
        @abc.abstractmethod
        def is_available(self) -> bool: ...
        @abc.abstractmethod
        def initialize(self, session_id: str, **kwargs) -> None: ...
        @abc.abstractmethod
        def get_tool_schemas(self) -> list: ...

    agent = types.ModuleType("agent")
    mod = types.ModuleType("agent.memory_provider")
    mod.MemoryProvider = MemoryProvider
    agent.memory_provider = mod
    monkeypatch.setitem(sys.modules, "agent", agent)
    monkeypatch.setitem(sys.modules, "agent.memory_provider", mod)
    monkeypatch.delitem(sys.modules, "archive.integrations.hermes", raising=False)
    return MemoryProvider


def test_hermes_provider(daemon, hermes_base):
    from archive.integrations.hermes import ArchiveMemoryProvider, register

    registered = []
    register(types.SimpleNamespace(register_memory_provider=registered.append))
    p = registered[0]
    assert isinstance(p, ArchiveMemoryProvider) and isinstance(p, hermes_base)
    assert p.name == "archive" and p.is_available()
    p.initialize("sess-1", hermes_home="/tmp/h", platform="cli", agent_context="primary")
    schemas = p.get_tool_schemas()
    assert {"task_start", "memory_remember"} <= {s["name"] for s in schemas}
    assert set(schemas[0]) == {"name", "description", "parameters"}
    out = json.loads(p.handle_tool_call("memory_remember", {"label": "Drift", "text": "2 cm"}))
    assert out["result"].startswith("ok: remembered")
    assert "Drift" in p.prefetch("how big is the drift")
    assert "Drift" in p.prefetch("how big is the drift")  # fresh: every turn, not once
    p.sync_turn("how big?", "About 2 cm.")
    eps = json.loads(p.handle_tool_call("ltm_episodes", {"limit": 10}))["result"]
    assert "user: how big?" in eps and "assistant: About 2 cm." in eps
    assert "how big is the drift" not in eps  # prefetch does not log
    p.handle_tool_call("task_start", {"title": "Measure drift"})
    sub = ArchiveMemoryProvider()
    sub.initialize("sess-1", agent_context="subagent")
    sub.handle_tool_call("task_start", {"title": "Sub work"})
    ctx = json.loads(p.handle_tool_call("task_context", {}))["result"]
    assert "Task: Measure drift" in ctx  # the subagent has its own task
    p.on_session_end([])
    assert json.loads(p.handle_tool_call("task_context", {}))["result"].startswith("no active task")
    assert p.system_prompt_block().startswith("Archive is your long-term memory")


def test_hermes_drop_in_folder_loads(hermes_base):
    sys.modules.pop("archive.integrations.hermes", None)
    spec_path = ROOT / "plugins" / "hermes" / "archive" / "__init__.py"
    import importlib.util

    spec = importlib.util.spec_from_file_location("hermes_plugin_archive", spec_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert callable(mod.register) and mod.ArchiveMemoryProvider().name == "archive"


def test_openclaw_tool_list_matches_daemon():
    tools = json.loads((ROOT / "plugins/openclaw/tools.json").read_text())
    assert tools == [s["function"] for s in Engine.specs()]
    manifest = json.loads((ROOT / "plugins/openclaw/openclaw.plugin.json").read_text())
    assert manifest["contracts"]["tools"] == [t["name"] for t in tools]
    assert manifest["kind"] == "memory"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_openclaw_plugin(daemon):
    p = subprocess.run(
        ["node", str(ROOT / "tests/integration/openclaw_harness.mjs"),
         (ROOT / "plugins/openclaw/index.js").as_uri()],
        capture_output=True, text=True, timeout=60, env={**os.environ},
    )  # fmt: skip
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    assert out["kind"] == "memory" and out["tools"] == len(Engine.specs())
    assert out["start"].startswith("ok: task")
    assert out["remember"].startswith("ok: remembered")
    assert "Lidar drift" in out["prompt"]["prependContext"]
    assert "user: how big is the drift?" in out["episodes"]
    assert "assistant: About 2 cm per boot." in out["episodes"]
    assert out["after"] == "no active task: call task_start"
