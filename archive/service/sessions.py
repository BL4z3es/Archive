"""Agent sessions over one shared long-term store (ADR-0018).

Each session (one agent conversation, keyed by `config.session_key`) has its
own `MemorySystem`, so its own STM and Limbo; all sessions share the store and
the embedder. STM, pins and the set of already shown Limbo nodes are saved to
`ARCHIVE_HOME/sessions/<hash>.json` after each change and restored on start.
Not thread-safe: the daemon calls this from its single worker thread.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from archive.context.assembler import LIMBO_HEADER, LIMBO_NOTE, STM_HEADER
from archive.context.budget import PROFILES, profile_for_window
from archive.contracts import (
    Clock,
    Embedder,
    LongTermStore,
    ModelProfile,
    Step,
    StepStatus,
    Task,
    utcnow,
)
from archive.core import MemorySystem
from archive.errors import ArchiveError
from archive.service.config import Settings, session_file


def resolve_profile(name: str) -> ModelProfile:
    if name in PROFILES:
        return PROFILES[name]
    try:
        window = int(name)
    except ValueError as exc:
        raise ValueError(f"profile must be one of {sorted(PROFILES)} or a window size") from exc
    return profile_for_window(window)


@dataclass
class Session:
    key: str
    ms: MemorySystem
    shown: set[str] = field(default_factory=set)  # Limbo node ids the agent has seen
    shown_task: str | None = None
    shown_stm: str = ""  # STM text last shown
    # this turn (since the last prompt): files edited, memory written, check sent
    turn_edits: list[str] = field(default_factory=list)
    turn_wrote: bool = False
    turn_nudged: bool = False

    def new_turn(self) -> None:
        self.turn_edits, self.turn_wrote, self.turn_nudged = [], False, False

    # ------------------------------------------------------------ context
    def _sync(self) -> None:
        if self.ms.limbo.task_id != self.shown_task:  # new task: nothing shown yet
            self.shown, self.shown_task, self.shown_stm = set(), self.ms.limbo.task_id, ""

    def _render(self, *, full: bool, max_chars: int | None) -> str:
        if self.ms.stm.task is None:
            return ""
        pack = self.ms.context()  # rebudgets; repacks Limbo if it no longer fits (R5)
        self._sync()
        ids = list(pack.limbo_ids) if full else [n for n in pack.limbo_ids if n not in self.shown]
        head = f"{STM_HEADER}\n{pack.stm_text}" if full or pack.stm_text != self.shown_stm else ""
        title = f"{LIMBO_HEADER}\n{LIMBO_NOTE}" if full else f"{LIMBO_HEADER} (new)"
        used = len(head) + len(title) + 80
        blocks, taken = [], []
        for nid in ids:
            block = self.ms.limbo.block(nid)
            if not block:
                continue
            if max_chars is not None and used + len(block) + 1 > max_chars:
                continue  # a smaller block may still fit
            blocks.append(block)
            taken.append(nid)
            used += len(block) + 1
        parts = [head] if head else []
        if blocks:
            left = len(ids) - len(taken)
            more = f"\n({left} more loaded; call task_context to see them)" if left else ""
            parts.append(f"{title}\n" + "\n".join(blocks) + more)
        self.shown = set(taken) if full else self.shown | set(taken)
        self.shown_stm = pack.stm_text
        return "\n\n".join(parts)

    def full_context(self, max_chars: int | None = None) -> str:
        """STM + Limbo (up to `max_chars`); what it shows is marked shown. '' without a task."""
        return self._render(full=True, max_chars=max_chars)

    def delta_context(self, max_chars: int | None = None) -> str:
        """STM if it changed, plus only Limbo blocks not shown before in this task."""
        return self._render(full=False, max_chars=max_chars)

    def forget_shown(self) -> None:
        """The host dropped earlier context (e.g. compaction): show everything again."""
        self.shown, self.shown_stm = set(), ""

    # ----------------------------------------------------------- snapshot
    def snapshot(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "stm": self.ms.stm.snapshot(),
            "pins": list(self.ms.limbo.pinned),
            "shown": sorted(self.shown),
            "shown_task": self.shown_task,
            "shown_stm": self.shown_stm,
        }

    def restore(self, data: dict[str, Any]) -> None:
        stm = data.get("stm") or {}
        t = stm.get("task")
        if not t:
            return
        created = t.get("created_at")
        task = Task(
            t["id"],
            t["title"],
            t.get("instruction", ""),
            tuple(t.get("refs", ())),
            datetime.fromisoformat(created) if created else None,
        )
        steps = [
            Step(s["id"], s["text"], StepStatus(s["status"]), tuple(s.get("refs", ())))
            for s in stm.get("steps", [])
        ]
        self.ms.stm.start(task, steps)
        if stm.get("focus"):
            self.ms.stm.focus(stm["focus"])
        for text in stm.get("reasoning", []):
            self.ms.stm.add_reasoning(text)
        for text in stm.get("notes", []):
            self.ms.stm.add_note(text)
        self.ms.set_profile(self.ms.profile)  # preloads Limbo for the restored task
        for nid in data.get("pins", []):
            try:
                self.ms.limbo.pin(nid)
            except ArchiveError:
                continue
        self.shown = set(data.get("shown", []))
        self.shown_task = data.get("shown_task")
        self.shown_stm = data.get("shown_stm", "")


class SessionRegistry:
    def __init__(
        self,
        store: LongTermStore,
        embedder: Embedder,
        settings: Settings,
        *,
        clock: Clock = utcnow,
        persist: bool = True,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.settings = settings
        self.clock = clock
        self.persist = persist
        self.profile = resolve_profile(settings.profile)
        self._sessions: dict[str, Session] = {}

    def __contains__(self, key: str) -> bool:
        return key in self._sessions

    def keys(self) -> list[str]:
        return sorted(self._sessions)

    def get(self, key: str) -> Session:
        sess = self._sessions.get(key)
        if sess is not None:
            return sess
        ms = MemorySystem(self.store, self.embedder, self.profile, clock=self.clock)
        sess = Session(key, ms)
        path = session_file(self.settings, key)
        if self.persist and path.exists():
            try:
                sess.restore(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, KeyError, ArchiveError):
                sess = Session(key, MemorySystem(self.store, self.embedder, self.profile,
                                                 clock=self.clock))  # fmt: skip
        self._sessions[key] = sess
        return sess

    def save(self, sess: Session) -> None:
        if not self.persist:
            return
        path = session_file(self.settings, sess.key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(sess.snapshot(), ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
