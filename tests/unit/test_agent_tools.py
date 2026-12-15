"""Agent write, task and code tools, and host events (ADR-0018, T-126)."""

import pytest

from archive.contracts import NodeKind
from archive.embed import get_embedder
from archive.ltm import InMemoryLTM
from archive.service.agent_tools import AGENT_SPECS, AgentTools
from archive.service.config import Settings
from archive.service.guide import GUIDE, NO_TASK
from archive.service.sessions import SessionRegistry


@pytest.fixture
def reg(tmp_path, clock):
    emb = get_embedder("hashing")
    store = InMemoryLTM(emb.embedder_id, clock)
    return SessionRegistry(store, emb, Settings(home=tmp_path), clock=clock, persist=False)


@pytest.fixture
def tools(reg):
    return AgentTools(reg.get("a"))


def _world(t: AgentTools) -> dict[str, str]:
    ids = {}
    for label, text, kind in [
        ("Orion rover", "school robotics rover project", "entity"),
        ("Lidar calibration", "put rover on flat floor, run lidar_cal", "skill"),
        ("ROS 2 Humble", "robot middleware release used by the rover", "entity"),
        ("Science fair poster", "A1 poster due in May", "entity"),
    ]:
        out = t.call("memory_remember", {"label": label, "text": text, "kind": kind})
        assert out.startswith("ok: remembered"), out
        ids[label] = out.split()[3]
    return ids


def test_specs_are_unique_and_include_read_tools(tools):
    names = [s["function"]["name"] for s in tools.specs]
    assert len(names) == len(set(names))
    assert {"ltm_search", "ltm_node", "limbo_pin", "memory_remember", "task_start"} <= set(names)
    assert all(s["function"]["parameters"]["type"] == "object" for s in AGENT_SPECS)


def test_remember_dedupes_on_folded_label_and_kind(tools):
    first = tools.call("memory_remember", {"label": "İSTANBUL", "text": "city", "kind": "entity"})
    nid = first.split()[3]
    same = tools.call("memory_remember", {"label": "istanbul", "kind": "entity"})
    assert same == f"ok: already known as {nid} (istanbul)"
    upd = tools.call(
        "memory_remember", {"label": "Istanbul", "text": "largest city", "kind": "entity"}
    )
    assert upd.startswith(f"ok: updated existing entity {nid}")
    assert len(tools.ms.store.node_history(nid)) == 2
    other_kind = tools.call("memory_remember", {"label": "istanbul", "kind": "concept"})
    assert other_kind.startswith("ok: remembered concept")


def test_remember_rejects_bad_input(tools):
    assert tools.call("memory_remember", {"label": "  "}) == "error: label is empty"
    assert tools.call("memory_remember", {"label": "x", "kind": "task"}).startswith("error")
    assert tools.call("memory_remember", {"label": "x", "kind": "nope"}).startswith("error")
    assert tools.call("memory_remember", {"text": "no label"}).startswith("error: bad arguments")
    assert tools.call("memory_remember", "{not json").startswith("error: arguments are not")
    assert tools.call("memory_remember", "[1]") == "error: arguments must be a JSON object"
    assert tools.call("no_such_tool", {}).startswith("error: unknown tool")


def test_relate_and_revise(tools):
    ids = _world(tools)
    a, b = ids["Orion rover"], ids["Lidar calibration"]
    out = tools.call("memory_relate", {"src": a, "relation": "requires", "dst": b})
    assert out.startswith(f"ok: linked {a} --requires--> {b}")
    again = tools.call("memory_relate", {"src": a, "relation": "requires", "dst": b})
    assert again.startswith("ok: already linked")
    assert (
        tools.call("memory_relate", {"src": a, "relation": "x", "dst": "nope"}) == "not found: nope"
    )
    assert tools.call("memory_relate", {"src": a, "relation": " ", "dst": b}).startswith("error")
    rev = tools.call("memory_revise", {"node_id": b, "text": "flat floor, then lidar_cal.py"})
    assert rev == f"ok: {b} is now version 2"
    assert tools.call("memory_revise", {"node_id": b}).startswith("error: give label")


def test_task_flow_shows_each_memory_once(tools):
    ids = _world(tools)
    out = tools.call(
        "task_start",
        {
            "title": "Fix the rover lidar",
            "instruction": "lidar drifts",
            "steps": ["calibrate", "check ROS"],
        },
    )
    assert out.startswith("ok: task ") and "## Short-term memory" in out
    assert ids["Lidar calibration"] in tools.s.shown
    # nothing new: no repeat of blocks already shown
    assert tools.call("task_context", {"full": False}) == "nothing new"
    focus = tools.call("step_focus", {"step_id": "s2"})
    assert focus.startswith("ok: focus on s2")
    assert "[doing] check ROS" in focus  # STM changed, so it is shown again
    assert tools.call("step_add", {"text": "write report"}) == "ok: step s3 added"
    assert tools.call("step_done", {"step_id": "s1"}).startswith("ok: s1 done")
    assert tools.call("task_note", {"text": "drift is 2 cm"}) == "ok: noted"
    assert "drift is 2 cm" in tools.call("task_context", {})
    # short references from Limbo work in write tools
    ref = next(r for r, n in tools.ms.limbo._by_alias.items() if n == ids["Orion rover"])
    out = tools.call("memory_relate", {"src": ref, "relation": "uses", "dst": ids["ROS 2 Humble"]})
    assert out.startswith(f"ok: linked {ids['Orion rover']}")
    end = tools.call("task_end", {})
    assert end.endswith("ended and archived")
    task_id = end.split()[2]
    assert tools.ms.store.get_node(task_id).kind == NodeKind.TASK
    assert tools.call("task_end", {}) == "no active task"
    assert tools.call("task_context", {}) == "no active task: call task_start"
    assert tools.call("step_add", {"text": "x"}).startswith("error: NoActiveTask")


def test_sessions_are_separate_over_one_graph(reg):
    a, b = AgentTools(reg.get("a")), AgentTools(reg.get("b"))
    a.call("task_start", {"title": "Task A"})
    nid = a.call("memory_remember", {"label": "Shared fact", "text": "both see it"}).split()[3]
    assert b.ms.stm.task is None
    assert nid in b.call("ltm_search", {"query": "shared fact"})
    b.call("task_start", {"title": "Task B"})
    assert a.ms.stm.task.title == "Task A" and b.ms.stm.task.title == "Task B"


def test_events_log_turns_and_inject(tools):
    _world(tools)
    assert tools.event("prompt", {"prompt": "hello"}, log_turns=True) == NO_TASK
    assert tools.event("prompt", {"prompt": "secret"}, log_turns=False) == NO_TASK
    eps = tools.ms.store.episodes(limit=10)
    assert [e.content for e in eps] == ["hello"]
    tools.call("task_start", {"title": "Rover lidar calibration"})
    assert tools.event("prompt", {"prompt": "go on"}, log_turns=True) == ""  # all shown
    tools.event("response", {"text": "done"}, log_turns=True)
    assert tools.ms.store.episodes(limit=10)[-1].role == "assistant"
    start = tools.event("session_start", {"source": "startup"}, log_turns=True)
    assert start.startswith(GUIDE) and "## Short-term memory" in start
    tools.event("session_start", {"source": "compact"}, log_turns=True)
    assert tools.s.shown  # re-shown after compaction
    tools.event("session_end", {}, log_turns=True)
    assert tools.ms.stm.task is None
    assert tools.event("bogus", {}, log_turns=True).startswith("error: unknown event")


def test_injection_respects_max_chars(tools):
    for i in range(40):
        tools.call(
            "memory_remember",
            {"label": f"Rover note {i}", "text": "rover lidar calibration detail " * 6},
        )
    tools.ms.start_task("Rover lidar calibration")
    full = tools.s.full_context(max_chars=1500)
    assert len(full) <= 1500 and "more loaded; call task_context" in full
    shown = set(tools.s.shown)
    delta = tools.s.delta_context(max_chars=1500)
    assert len(delta) <= 1500
    assert shown < tools.s.shown  # the rest comes in later turns, never twice


def test_session_end_keeps_task_for_resume_unless_cleared(tools):
    _world(tools)
    tools.call("task_start", {"title": "Rover lidar calibration", "steps": ["measure"]})
    tid = tools.ms.stm.task.id
    tools.event("session_end", {"reason": "prompt_input_exit"}, log_turns=True)
    assert tools.ms.stm.task.id == tid  # kept for --resume
    assert tools.ms.store.get_node(tid).text == "Plan: [todo] measure"
    tools.call("step_done", {"step_id": "s1"})
    tools.event("session_end", {"reason": "clear"}, log_turns=True)
    assert tools.ms.stm.task is None
    assert tools.ms.store.get_node(tid).text == "Plan: [done] measure"  # revised, not stale
    assert len(tools.ms.store.node_history(tid)) == 2


def test_recall_without_task(tools):
    ids = _world(tools)
    out = tools.event("prompt", {"prompt": "rover lidar calibration"}, log_turns=True)
    assert out.startswith("## Archive: long-term memories") and out.endswith(NO_TASK)
    assert ids["Lidar calibration"] in out
    assert "Science fair poster" not in out
    again = tools.event("prompt", {"prompt": "rover lidar calibration"}, log_turns=True)
    assert again == NO_TASK  # each memory once
    assert tools.event("prompt", {"prompt": "zzz qqq"}, log_turns=True) == NO_TASK


def test_secrets_never_reach_memory(tools):
    out = tools.call(
        "memory_remember",
        {"label": "Deploy key", "text": "use ghp_abcdefghijklmnopqrstuvwxyz0123456789"},
    )
    assert "1 secret-like value(s) were replaced" in out
    nid = out.split()[3]
    assert tools.ms.store.get_node(nid).text == "use [REDACTED:github-token]"
    tools.event("prompt", {"prompt": "my key is AKIAABCDEFGHIJKLMNOP"}, log_turns=True)
    assert tools.ms.store.episodes(limit=5)[-1].content == "my key is [REDACTED:aws-key-id]"


def test_end_of_turn_memory_check(tools):
    from archive.service.guide import STOP_NUDGE

    ev = lambda name, payload: tools.event(name, payload, log_turns=True, stop_nudge=True)  # noqa: E731
    ev("prompt", {"prompt": "fix it"})
    assert ev("response", {"text": "done", "nudge": True}) == ""  # no edits: no check
    ev("prompt", {"prompt": "fix it"})
    ev("edited", {"path": "/r/a.py"})
    assert ev("response", {"text": "done", "nudge": True}) == STOP_NUDGE
    assert ev("response", {"text": "done", "nudge": True}) == ""  # once per turn
    ev("prompt", {"prompt": "again"})
    ev("edited", {"path": "/r/a.py"})
    tools.call("memory_remember", {"label": "Rule", "text": "x"})
    assert ev("response", {"text": "done", "nudge": True}) == ""  # already saved
    ev("prompt", {"prompt": "again"})
    ev("edited", {"path": "/r/a.py"})
    assert ev("response", {"text": "done", "nudge": False}) == ""  # stop_hook_active
    off = tools.event("response", {"text": "d", "nudge": True}, log_turns=True, stop_nudge=False)
    assert off == ""
