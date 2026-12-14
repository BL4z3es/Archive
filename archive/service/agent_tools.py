"""Tools an agent uses through the daemon (ADR-0018), plus host events.

Read tools are the five `LTMTools` tools, unchanged. This module adds write,
task and code tools. Like `LTMTools.call`, `AgentTools.call` returns a string
for every input and never raises on bad model input ("error: ...").
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

from archive.casefold import fold
from archive.code.indexer import index_path, write_memo
from archive.contracts import Edge, NodeKind
from archive.errors import ArchiveError
from archive.service.guide import GUIDE, NO_TASK
from archive.service.sessions import Session

KINDS = [k.value for k in NodeKind if k is not NodeKind.TASK]
MAX_EPISODE_CHARS = 20_000
NODE_REF = "A node id, or a short reference like #3 shown in the loaded memory."


def _fn(name: str, description: str, props: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": props, "required": required},
        },
    }


_STR = {"type": "string"}
_STRS = {"type": "array", "items": {"type": "string"}}
_REF = {"type": "string", "description": NODE_REF}

AGENT_SPECS: list[dict] = [
    _fn(
        "memory_remember",
        "Save one piece of knowledge to long-term memory (a fact, decision, preference, "
        "procedure, person, project). A node with the same label and kind is updated, not "
        "duplicated. Never store secrets.",
        {
            "label": {"type": "string", "description": "Short name, e.g. 'Deploy procedure'."},
            "text": {"type": "string", "description": "The content, self-contained."},
            "kind": {"type": "string", "enum": KINDS, "default": "concept"},
            "lang": {"type": "string", "description": "tr, en, mixed or und", "default": "und"},
        },
        ["label"],
    ),
    _fn(
        "memory_relate",
        "Link two nodes with a short relation word, e.g. 'uses', 'part of', 'decided by'.",
        {
            "src": _REF,
            "relation": _STR,
            "dst": _REF,
            "weight": {"type": "number", "minimum": 0.05, "maximum": 1.0, "default": 1.0},
        },
        ["src", "relation", "dst"],
    ),
    _fn(
        "memory_revise",
        "Correct or update a node. The old version is kept as history.",
        {"node_id": _REF, "label": _STR, "text": _STR},
        ["node_id"],
    ),
    _fn(
        "task_start",
        "Start a new task: clears and reloads the working memory (Limbo) for it. Returns "
        "the task and the loaded memory.",
        {
            "title": _STR,
            "instruction": _STR,
            "steps": _STRS,
            "refs": {**_STRS, "description": "Node ids the task needs."},
        },
        ["title"],
    ),
    _fn(
        "step_add",
        "Add a step to the current task's plan.",
        {"text": _STR, "position": {"type": "integer", "minimum": 0}},
        ["text"],
    ),
    _fn(
        "step_focus",
        "Focus a step (e.g. 's2'); memory reloads for it. Returns newly loaded memory.",
        {"step_id": _STR},
        ["step_id"],
    ),
    _fn(
        "step_done",
        "Mark a step done. Returns newly loaded memory.",
        {"step_id": _STR},
        ["step_id"],
    ),
    _fn(
        "task_note", "Add a note to the current task's short-term memory.", {"text": _STR}, ["text"]
    ),
    _fn(
        "task_context",
        "Show the current task and loaded memory. full=false shows only what is new.",
        {"full": {"type": "boolean", "default": True}},
        [],
    ),
    _fn("task_end", "Finish the current task; it is archived in long-term memory.", {}, []),
    _fn(
        "code_index",
        "Index Python code under a path (file or folder) as one node per file, class and "
        "function. Re-run after changes; unchanged code is skipped.",
        {"path": _STR},
        ["path"],
    ),
    _fn(
        "code_memo",
        "Write the memo of a function, class or file (any language): what it does, why, "
        "traps. qualname like 'Class.method'; empty for the file itself.",
        {
            "path": _STR,
            "qualname": _STR,
            "memo": _STR,
            "language": {"type": "string", "description": "e.g. python, typescript"},
        },
        ["path", "memo"],
    ),
]

WRITE_TOOLS = frozenset(s["function"]["name"] for s in AGENT_SPECS)


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


class AgentTools:
    def __init__(self, session: Session, *, on_change: Callable[[Session], None] = lambda s: None):
        self.s = session
        self.ms = session.ms
        self.on_change = on_change

    @property
    def specs(self) -> list[dict]:
        return list(self.ms.tools.specs) + list(AGENT_SPECS)

    def _id(self, ref: Any) -> str:
        return self.ms.limbo.resolve(str(ref))

    # -------------------------------------------------------------- dispatch
    def call(self, name: str, arguments: dict | str | None) -> str:
        if name not in WRITE_TOOLS:
            out = self.ms.tools.call(name, arguments)
            if name == "limbo_pin" and out.startswith("ok"):
                self.on_change(self.s)
            return out
        try:
            args: Any = json.loads(arguments) if isinstance(arguments, str) else arguments
        except json.JSONDecodeError as exc:
            return f"error: arguments are not valid JSON ({exc.msg})"
        if args is None:
            args = {}
        if not isinstance(args, dict):
            return "error: arguments must be a JSON object"
        handler = getattr(self, f"_t_{name}")
        try:
            out = handler(**args)
        except TypeError as exc:
            return f"error: bad arguments for {name}: {exc}"
        except (ArchiveError, ValueError, OSError) as exc:
            return f"error: {type(exc).__name__}: {exc}"
        self.on_change(self.s)
        return out

    # ------------------------------------------------------------ memory
    def _find_same(self, label: str, kind: NodeKind) -> str | None:
        key = fold(label).strip()
        for hit in self.ms.store.text_search(label, 10, kinds=[kind]):
            node = self.ms.store.get_node(hit.id)
            if node is not None and fold(node.label).strip() == key:
                return node.id
        return None

    def _t_memory_remember(
        self, label: str, text: str = "", kind: str = "concept", lang: str = "und"
    ) -> str:
        label, text = str(label).strip(), str(text).strip()
        if not label:
            return "error: label is empty"
        nk = NodeKind(kind)
        if nk is NodeKind.TASK:
            return "error: task nodes are written by task_end"
        same = self._find_same(label, nk)
        if same is not None:
            cur = self.ms.store.get_node(same)
            if cur is not None and text and text != cur.text:
                self.ms.revise(same, text=text)
                return f"ok: updated existing {kind} {same} ({label}); old version kept"
            return f"ok: already known as {same} ({label})"
        node = self.ms.remember(label, text, nk, lang=str(lang))
        return f"ok: remembered {kind} {node.id} ({label})"

    def _t_memory_relate(self, src: str, relation: str, dst: str, weight: float = 1.0) -> str:
        src, dst, relation = self._id(src), self._id(dst), str(relation).strip()
        if not relation:
            return "error: relation is empty"
        for nid in (src, dst):
            if self.ms.store.get_node(nid) is None:
                return f"not found: {nid}"
        for e in self.ms.store.edges_of(src, "out"):
            if e.dst == dst and e.relation == relation:
                return f"ok: already linked {src} --{relation}--> {dst} ({e.id})"
        w = min(1.0, max(0.05, float(weight)))
        edge = self.ms.store.add_edge(Edge(_new_id("e"), src, dst, relation, w))
        return f"ok: linked {src} --{relation}--> {dst} ({edge.id})"

    def _t_memory_revise(self, node_id: str, label: str | None = None, text: str | None = None):
        nid = self._id(node_id)
        if self.ms.store.get_node(nid) is None:
            return f"not found: {nid}"
        if label is None and text is None:
            return "error: give label or text"
        node = self.ms.revise(nid, label=label, text=text)
        return f"ok: {nid} is now version {node.version}"

    # -------------------------------------------------------------- task
    def _t_task_start(
        self,
        title: str,
        instruction: str = "",
        steps: list[str] | None = None,
        refs: list[str] | None = None,
    ) -> str:
        if not str(title).strip():
            return "error: title is empty"
        rep = self.ms.start_task(
            str(title).strip(),
            str(instruction),
            steps=[str(s) for s in steps or []],
            refs=[self._id(r) for r in refs or []],
        )
        text = self.s.full_context()
        return f"ok: task {rep.task_id} started; {len(rep.loaded)} memories loaded\n\n{text}"

    def _t_step_add(self, text: str, position: int | None = None) -> str:
        step = self.ms.add_step(str(text), position=position)
        return f"ok: step {step.id} added"

    def _after_refocus(self, head: str) -> str:
        delta = self.s.delta_context()
        return f"{head}\n\n{delta}" if delta else f"{head}; no new memory loaded"

    def _t_step_focus(self, step_id: str) -> str:
        self.ms.focus(str(step_id))
        return self._after_refocus(f"ok: focus on {step_id}")

    def _t_step_done(self, step_id: str) -> str:
        self.ms.complete(str(step_id))
        return self._after_refocus(f"ok: {step_id} done")

    def _t_task_note(self, text: str) -> str:
        self.ms.note(str(text))
        return "ok: noted"

    def _t_task_context(self, full: bool = True) -> str:
        if self.ms.stm.task is None:
            return "no active task: call task_start"
        text = self.s.full_context() if full else self.s.delta_context()
        return text or "nothing new"

    def _t_task_end(self) -> str:
        tid = self.ms.end_task()
        if tid is None:
            return "no active task"
        kept = self.ms.store.get_node(tid) is not None
        return f"ok: task {tid} ended" + (" and archived" if kept else "")

    # -------------------------------------------------------------- code
    def _t_code_index(self, path: str) -> str:
        rep = index_path(self.ms.store, self.ms.embedder, str(path))
        return f"ok: {rep.summary()}"

    def _t_code_memo(
        self, path: str, memo: str, qualname: str = "", language: str | None = None
    ) -> str:
        if not str(memo).strip():
            return "error: memo is empty"
        node = write_memo(
            self.ms.store, self.ms.embedder, str(path), str(qualname), str(memo),
            language=language,
        )  # fmt: skip
        return f"ok: memo saved on {node.id} (version {node.version})"

    # ------------------------------------------------------------ events
    def event(self, name: str, payload: dict[str, Any], *, log_turns: bool) -> str:
        """Host lifecycle events (hooks). Returns context text to inject, or ''.

        `payload["max_chars"]` caps the returned text (Claude Code: 10,000 chars)."""
        cap = payload.get("max_chars")
        cap = int(cap) if isinstance(cap, int | float | str) and str(cap).isdigit() else None
        if name == "session_start":
            if payload.get("source") in ("compact", "clear", "resume"):
                self.s.forget_shown()  # the host no longer holds what was shown
            room = None if cap is None else max(0, cap - len(GUIDE) - 2)
            ctx = self.s.full_context(room)
            out = GUIDE + (f"\n\n{ctx}" if ctx else "")
        elif name == "prompt":
            prompt = str(payload.get("prompt", ""))
            if log_turns and prompt.strip():
                self.ms.log("user", prompt[:MAX_EPISODE_CHARS])
            out = NO_TASK if self.ms.stm.task is None else self.s.delta_context(cap)
        elif name == "response":
            text = str(payload.get("text", ""))
            if log_turns and text.strip():
                self.ms.log("assistant", text[:MAX_EPISODE_CHARS])
            out = ""
        elif name == "session_end":
            self.ms.end_task()
            out = ""
        else:
            return f"error: unknown event {name!r}"
        self.on_change(self.s)
        return out
