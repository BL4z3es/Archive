"""archive <command> (also `python -m archive <command>`)

| Command | What it does |
|---|---|
| `demo [--embedder hashing] [--profile small-8k]` | Bilingual scenario through the three tiers |
| `daemon {run,start,stop,status}` | The shared background Archive (ADR-0018) |
| `mcp [--host NAME] [--session KEY]` | stdio MCP server for any MCP host; needs the `mcp` extra |
| `hook <Event>` | Claude Code hook adapter: JSON on stdin, context on stdout |
| `call <tool> [JSON args] [--session KEY]` | One tool call through the daemon |
| `index <path> [--session KEY]` | Index Python code under `path` as code memos |

Imports are lazy: `hook` must start fast and never loads numpy.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from archive.core import MemorySystem


def build(ms: MemorySystem) -> None:
    from archive.contracts import NodeKind

    r = ms.remember
    r(
        "Orion projesi",
        "Okul robotik takımının otonom rover projesi.",
        NodeKind.ENTITY,
        node_id="orion",
        lang="tr",
    )
    r(
        "Lidar kalibrasyonu",
        "Rover'ı düz zemine koy, lidar_cal.py çalıştır, ofseti kaydet.",
        NodeKind.SKILL,
        node_id="lidar_cal",
        lang="tr",
    )
    r(
        "lidar_cal.py",
        "Kalibrasyon betiği; ROS 2 Humble gerektirir.",
        NodeKind.ENTITY,
        node_id="lidar_script",
        lang="tr",
    )
    r(
        "ROS 2 Humble",
        "Robot middleware release used by the rover.",
        NodeKind.ENTITY,
        node_id="ros2",
        lang="en",
    )
    r("Elif", "Orion yazılım sorumlusu.", NodeKind.ENTITY, node_id="elif", lang="tr")
    r(
        "Science fair poster",
        "A1 poster for the regional science fair, due in May.",
        NodeKind.ENTITY,
        node_id="poster",
        lang="en",
    )
    r(
        "Poster layout",
        "Title band, three result panels, QR code to the repo, 40 pt minimum.",
        NodeKind.SKILL,
        node_id="poster_layout",
        lang="en",
    )
    r(
        "Canva",
        "Design tool the team uses for posters.",
        NodeKind.ENTITY,
        node_id="canva",
        lang="en",
    )
    for src, rel, dst in [
        ("orion", "gerektirir", "lidar_cal"),
        ("lidar_cal", "kullanır", "lidar_script"),
        ("lidar_script", "requires", "ros2"),
        ("elif", "works on", "orion"),
        ("poster", "follows", "poster_layout"),
        ("poster_layout", "made with", "canva"),
    ]:
        ms.relate(src, rel, dst)
    ms.log("user", "Elif dedi ki lidar her açılışta kayıyor.", mentions=("elif", "lidar_cal"))


def show(title: str, ms: MemorySystem) -> None:
    pack = ms.context()
    b = pack.budget
    print(f"\n===== {title} =====")
    print(
        f"window={b.window} stm={b.stm_tokens} limbo_budget={b.limbo_tokens} "
        f"used={pack.tokens} limbo={list(pack.limbo_ids)}"
    )
    print(pack.text)


def demo(embedder: str, profile: str) -> int:
    from archive.core import MemorySystem

    ms = MemorySystem.open(None, embedder=embedder, profile=profile)
    build(ms)
    ms.start_task(
        "Orion rover lidar kayması",
        "Lidar her açılışta kayıyor; düzelt.",
        steps=["Kalibrasyonu tekrar yap", "ROS sürümünü kontrol et"],
    )
    show("Task 1 started (Limbo preloaded)", ms)
    ms.focus("s2")
    show("Task 1, focus on step 2 (Limbo refocused)", ms)
    print("\n----- ltm_search('poster') -----")
    print(ms.tools.call("ltm_search", {"query": "poster", "k": 2}))
    ms.start_task("Prepare the science fair poster", "Lay out the poster for May.")
    show("Task 2 started (Limbo cleared and preloaded)", ms)
    print("\n----- ltm_history('lidar_cal') -----")
    print(ms.tools.call("ltm_history", {"node_id": "lidar_cal"}))
    ms.close()
    return 0


def daemon(action: str) -> int:
    from archive.service.client import ArchiveClient, DaemonUnavailable
    from archive.service.config import Settings

    settings = Settings.from_env()
    if action == "run":
        import logging

        from archive.service.daemon import serve

        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
        )
        return serve(settings)
    client = ArchiveClient(settings, autostart=action == "start")
    if action == "stop":
        if settings.remote:
            print(f"hosted daemon at {settings.url}: stop it where it runs")
            return 1
        print("stopped" if client.shutdown() else "not running")
        return 0
    try:
        health = client.ensure() if action == "start" else client.health()
    except DaemonUnavailable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(health, indent=2) if health else "not running")
    return 0 if health or action == "status" else 1


def call(tool: str, args: str, session: str | None) -> int:
    from archive.service.client import ArchiveClient, DaemonUnavailable
    from archive.service.config import session_key

    try:
        parsed = json.loads(args) if args else {}
        out = ArchiveClient().call(session or session_key("cli"), tool, parsed)
    except (ValueError, DaemonUnavailable) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(out)
    return 1 if out.startswith("error:") else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="archive")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("demo", help="walk the three tiers in memory")
    d.add_argument("--embedder", default="hashing")
    d.add_argument("--profile", default="small-8k")
    dm = sub.add_parser("daemon", help="the shared background Archive")
    dm.add_argument("action", choices=["run", "start", "stop", "status"])
    m = sub.add_parser("mcp", help="stdio MCP server (needs the mcp extra)")
    m.add_argument("--host", default="mcp", help="host name used in the session key")
    m.add_argument("--session", default=None)
    h = sub.add_parser("hook", help="Claude Code hook adapter")
    h.add_argument("event")
    c = sub.add_parser("call", help="one tool call through the daemon")
    c.add_argument("tool")
    c.add_argument("args", nargs="?", default="")
    c.add_argument("--session", default=None)
    ix = sub.add_parser("index", help="index Python code as code memos")
    ix.add_argument("path")
    ix.add_argument("--session", default=None)
    a = p.parse_args(argv)

    if a.command == "demo":
        return demo(a.embedder, a.profile)
    if a.command == "daemon":
        return daemon(a.action)
    if a.command == "mcp":
        from archive.service.mcp_server import run

        return run(a.host, a.session)
    if a.command == "hook":
        from archive.service.hooks import run

        return run(a.event)
    if a.command == "call":
        return call(a.tool, a.args, a.session)
    if a.command == "index":
        return call("code_index", json.dumps({"path": os.path.abspath(a.path)}), a.session)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
