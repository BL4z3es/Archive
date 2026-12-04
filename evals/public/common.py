"""Shared graph building for public chat benchmarks (evals/README.md §3.2).

A haystack of sessions becomes a World:
    turn    MEMORY node  (label "<speaker> @ <session date>", text capped)
    session ENTITY node; edge turn --in session--> session (0.5)
    edge turn --next--> following turn in the same session (0.5)
    entity  CONCEPT node for capitalised words / numbers seen in >= 2 turns
            and <= 30% of sessions; edge turn --mentions--> entity (0.3),
            at most 5 per turn, most frequent first
Every turn is also an Episode. Heuristic on purpose: no LLM extraction.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from archive.casefold import fold
from archive.contracts import Edge, Episode, Node, NodeKind
from evals.bench.world import BenchTask, World

TEXT_CAP = 1500
# v5 (ADR-0016): turns longer than TEXT_CAP are split into consecutive parts instead
# of being truncated (29% of LongMemEval turns are longer; answers deep in long
# assistant replies were lost). False reproduces the graphs behind v1-v4 numbers.
SPLIT_LONG_TURNS = True
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def split_text(text: str, cap: int = TEXT_CAP) -> list[str]:
    """Parts of at most `cap` characters, cut at paragraph, then sentence, then hard."""
    if len(text) <= cap:
        return [text]
    pieces: list[str] = []
    for para in (p.strip() for p in text.split("\n\n")):
        if not para:
            continue
        units = [para] if len(para) <= cap else _SENTENCE_END.split(para)
        for u in units:
            while len(u) > cap:  # one sentence longer than the cap
                pieces.append(u[:cap])
                u = u[cap:]
            if u:
                pieces.append(u)
    parts: list[str] = []
    for piece in pieces:
        sep = "\n\n" if parts and "\n\n" in text else " "
        if parts and len(parts[-1]) + len(sep) + len(piece) <= cap:
            parts[-1] = parts[-1] + sep + piece
        else:
            parts.append(piece)
    return parts


MAX_MENTIONS = 5
FALLBACK_START = datetime(2023, 1, 1, tzinfo=UTC)
STOPWORDS = {
    "the", "and", "but", "for", "you", "your", "yes", "not", "this", "that", "what", "when",
    "how", "why", "who", "can", "are", "was", "with", "have", "has", "had", "its", "our",
    "they", "them", "she", "his", "her", "him", "there", "here", "then", "also", "just",
    "thanks", "thank", "sure", "okay", "well", "great", "hey", "wow", "hello", "here's",
    "i'm", "it's", "that's", "let's", "i've", "i'd", "i'll", "don't", "monday", "tuesday",
    "wednesday", "thursday", "friday", "saturday", "sunday",
}  # fmt: skip
_CAP = re.compile(r"(?<![\w'])([A-ZÇĞİÖŞÜ][\w'’-]{2,})")
_NUM = re.compile(r"(?<![\w.])(\d{3,})(?!\w|\.\d)")
_SENT_START = re.compile(r"(^|[.!?:]\s+|\n\s*)$")


@dataclass
class Turn:
    node_id: str
    speaker: str
    text: str


@dataclass
class Session:
    node_id: str
    label: str
    when: datetime
    turns: list[Turn] = field(default_factory=list)


@dataclass
class Stats:
    turns: int = 0
    capped: int = 0
    capped_gold: int = 0
    bad_dates: int = 0
    entities: int = 0


def entity_terms(text: str) -> list[str]:
    """Folded capitalised words (not sentence-initial) and 3+ digit numbers."""
    out = []
    for m in _CAP.finditer(text):
        if _SENT_START.search(text[: m.start()]):
            continue
        term = fold(m.group(1).strip("'’-"))
        if len(term) >= 3 and term not in STOPWORDS:
            out.append(term)
    out.extend(m.group(1) for m in _NUM.finditer(text))
    return out


def build_world(
    suite: str,
    seed: int,
    sessions: list[Session],
    tasks: list[BenchTask],
    meta: dict,
    stats: Stats,
    split: bool | None = None,
) -> World:
    split = SPLIT_LONG_TURNS if split is None else split
    parts_of: dict[str, list[str]] = {}  # turn id -> its part node ids (v5)
    nodes: dict[str, Node] = {}
    edges: list[Edge] = []
    episodes: list[Episode] = []
    gold = set().union(*(t.gold for t in tasks)) if tasks else set()

    def edge(src: str, rel: str, dst: str, w: float) -> None:
        edges.append(Edge(f"{src}>{rel}>{dst}", src, dst, rel, w))

    turn_terms: dict[str, list[str]] = {}
    term_turns: Counter[str] = Counter()
    term_sessions: dict[str, set[str]] = {}
    for s in sessions:
        nodes[s.node_id] = Node(s.node_id, NodeKind.ENTITY, s.label, "", "en")
        prev = None
        for i, t in enumerate(s.turns):
            stats.turns += 1
            if len(t.text) > TEXT_CAP:
                stats.capped += 1
                stats.capped_gold += t.node_id in gold
            texts = split_text(t.text) if split else [t.text[:TEXT_CAP]]
            ids = [t.node_id] + [f"{t.node_id}#p{k}" for k in range(2, len(texts) + 1)]
            parts_of[t.node_id] = ids
            role = "user" if t.speaker.lower() == "user" else "assistant"
            if t.speaker.lower() not in ("user", "assistant"):
                role = "user"
            for k, (nid, text) in enumerate(zip(ids, texts, strict=True), 1):
                label = f"{t.speaker} @ {s.when:%Y-%m-%d}"
                if len(ids) > 1:
                    label += f" (part {k}/{len(ids)})"
                at = s.when + timedelta(seconds=i, milliseconds=k - 1)
                attrs = {"at": at.isoformat()}
                if len(ids) > 1:
                    attrs["part_of"] = t.node_id
                nodes[nid] = Node(nid, NodeKind.MEMORY, label, text, "en", attrs)
                edge(nid, "in session", s.node_id, 0.5)
                if prev is not None:
                    edge(prev, "next", nid, 0.5)
                prev = nid
                episodes.append(Episode(f"ep:{nid}", role, text, None, at, (nid,)))
                terms = entity_terms(text)
                turn_terms[nid] = terms
                for term in set(terms):
                    term_turns[term] += 1
                    term_sessions.setdefault(term, set()).add(s.node_id)

    n_sessions = max(1, len(sessions))
    keep = {
        term
        for term, n in term_turns.items()
        if n >= 2 and len(term_sessions[term]) <= 0.3 * n_sessions
    }
    for term in sorted(keep):
        nid = f"{suite[:3]}:{meta['id']}:ent:{term}"
        nodes[nid] = Node(nid, NodeKind.CONCEPT, term, "", "en")
    stats.entities += len(keep)
    for tid, terms in turn_terms.items():
        counts = Counter(t for t in terms if t in keep)
        chosen = sorted(counts, key=lambda t: (-term_turns[t], t))[:MAX_MENTIONS]
        for term in chosen:
            edge(tid, "mentions", f"{suite[:3]}:{meta['id']}:ent:{term}", 0.3)

    if any(len(v) > 1 for v in parts_of.values()):  # a split gold turn needs all its parts

        def grow(ids: frozenset[str]) -> frozenset[str]:
            return frozenset(p for i in ids for p in parts_of.get(i, [i]))

        tasks = [
            replace(
                bt,
                gold=grow(bt.gold),
                step_gold={k: grow(v) for k, v in bt.step_gold.items()},
                gold_tags={
                    p: tags for i, tags in bt.gold_tags.items() for p in parts_of.get(i, [i])
                },
            )
            for bt in tasks
        ]
    episodes.sort(key=lambda e: (e.occurred_at, e.id))
    world = World(
        seed=seed,
        suite=suite,
        nodes=tuple(nodes[k] for k in sorted(nodes)),
        edges=tuple(edges),
        episodes=tuple(episodes),
        tasks=tuple(tasks),
        meta={**meta, "text_cap": TEXT_CAP, "split_long_turns": split},
    )
    validate(world)
    return world


def validate(world: World) -> None:
    ids = [n.id for n in world.nodes]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{world.meta.get('id')}: duplicate node ids")
    known = set(ids)
    edge_ids = [e.id for e in world.edges]
    if len(edge_ids) != len(set(edge_ids)):
        raise ValueError(f"{world.meta.get('id')}: duplicate edge ids")
    for e in world.edges:
        if e.src not in known or e.dst not in known:
            raise ValueError(f"{world.meta.get('id')}: edge {e.id} has a missing endpoint")
    for t in world.tasks:
        if not t.gold:
            raise ValueError(f"{world.meta.get('id')}: task {t.task.id} has empty gold")
        missing = t.gold - known
        if missing:
            raise ValueError(f"{world.meta.get('id')}: gold not in nodes: {sorted(missing)[:3]}")


def parse_date(raw: str, formats: list[str], fallback: datetime, stats: Stats) -> datetime:
    for fmt in formats:
        try:
            return datetime.strptime(raw.strip(), fmt).replace(tzinfo=UTC)
        except (ValueError, AttributeError):
            continue
    stats.bad_dates += 1
    return fallback
