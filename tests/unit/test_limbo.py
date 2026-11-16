"""Limbo acceptance tests (T-103 criterion 2) on a hand-built graph with a
keyword embedder, so every cosine is known exactly."""

import itertools
from dataclasses import replace

import numpy as np
import pytest

from archive.casefold import tokens
from archive.contracts import (
    AccessReason,
    Edge,
    LimboConfig,
    Node,
    NodeKind,
    Step,
    Task,
)
from archive.embed import HashingEmbedder
from archive.errors import EmbedderMismatch, NoActiveTask, NotFound
from archive.limbo import Limbo
from archive.ltm import InMemoryLTM
from archive.stm import ShortTermMemory
from archive.tokens import CharTokenCounter

TOPICS = ["rover", "poster", "cook", "xone", "xtwo", "xthree", "hub", "wheel"]


class KeywordEmbedder:
    embedder_id = "kw@test:8"
    dim = len(TOPICS)

    def embed(self, texts):
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for r, t in enumerate(texts):
            for tok in tokens(t):
                if tok in TOPICS:
                    out[r, TOPICS.index(tok)] += 1.0
        n = np.linalg.norm(out, axis=1, keepdims=True)
        n[n == 0] = 1.0
        return out / n


EMB = KeywordEmbedder()
CFG = LimboConfig(seed_k=3, text_seed_k=0, use_text=False, min_score=0.05)


def build(clock, hub=True):
    s = InMemoryLTM(EMB.embedder_id, clock)

    def add(i, label, text="", kind=NodeKind.CONCEPT):
        n = Node(i, kind, label, text)
        s.add_node(n, EMB.embed([n.embed_text()])[0])

    add("A", "rover", "the rover")
    add("G", "rover wheel", "wheel of the rover")
    add("B", "xone part", "xone")  # 1 hop from A, orthogonal to queries
    add("C", "xtwo part", "xtwo")  # 2 hops from A
    add("F", "xone twin", "xone")  # embedding twin of B, no edges
    add("P", "poster", "the poster", NodeKind.SKILL)
    add("Q", "xthree layout", "xthree")  # 1 hop from P
    add("K", "cook", "cook pasta")
    add("H", "hub", "hub")
    for x in ("L1", "L2", "L3", "L4"):
        add(x, f"cook {x}", "cook")
    for i, (a, b) in enumerate([("A", "B"), ("B", "C"), ("P", "Q")]):
        s.add_edge(Edge(f"e{i}", a, b, "uses"))
    for n in sorted(s.node_ids()) if hub else []:
        if n != "H":
            s.add_edge(Edge(f"h{n}", "H", n, "related"))
    return s


def stm_for(title, steps=(), clock=None):
    m = ShortTermMemory(clock) if clock else ShortTermMemory()
    m.start(Task("t-" + title, title), [Step(f"s{i}", t) for i, t in enumerate(steps)])
    return m


@pytest.fixture
def store(clock):
    return build(clock)


def ids(limbo):
    return set(limbo.node_ids)


def test_a_two_hop_needs_graph(store):
    on = Limbo(store, EMB, config=CFG)
    on.preload(stm_for("rover"), 10_000)
    off = Limbo(store, EMB, config=replace(CFG, use_graph=False))
    off.preload(stm_for("rover"), 10_000)
    assert "C" in ids(on)
    entry = next(e for e in on.entries if e.node_id == "C")
    assert entry.hops == 2 and any(r.startswith("edge:uses:B") for r in entry.reasons)
    assert "C" not in ids(off) and "B" not in ids(off)


def test_b_hub_damped(store):
    lim = Limbo(store, EMB, config=CFG)
    cands = {e.node_id: e.score for e in lim.candidates(stm_for("rover"))}
    assert cands["A"] > cands["H"] and cands["G"] > cands["H"]
    # the hub's activation is divided by sqrt(degree) of its source; it stays below a direct hit
    assert cands["H"] < 0.5


def test_c_embedding_expansion(clock):
    store = build(clock, hub=False)  # without the hub, F (B's twin, no edges) is unreachable
    base = replace(CFG, expand_top=4, expand_k=2)
    on = Limbo(store, EMB, config=replace(base, use_expand=True))
    off = Limbo(store, EMB, config=replace(base, use_expand=False))
    on.preload(stm_for("rover"), 10_000)
    off.preload(stm_for("rover"), 10_000)
    assert "F" in ids(on) and "F" not in ids(off)
    f = next(e for e in on.entries if e.node_id == "F")
    assert any(r.startswith("near:") for r in f.reasons)


@pytest.mark.parametrize("budget", [0, 30, 120, 100_000])
def test_d_budget_respected(store, budget):
    counter = CharTokenCounter()
    lim = Limbo(store, EMB, counter, CFG)
    rep = lim.preload(stm_for("rover"), budget)
    assert counter.count(lim.render()) <= budget
    assert rep.used_tokens == lim.used_tokens <= budget
    if budget == 0:
        assert lim.node_ids == ()


def test_d_bigger_budget_superset(store):
    sets = []
    for b in (40, 80, 160, 100_000):
        lim = Limbo(store, EMB, config=CFG)
        lim.preload(stm_for("rover"), b)
        sets.append(ids(lim))
    for small, big in itertools.pairwise(sets):
        assert small <= big
    full = Limbo(store, EMB, config=CFG)
    full.preload(stm_for("rover"), 100_000)
    scores = [e.score for e in full.entries]
    assert scores == sorted(scores, reverse=True)


def test_e_pins_and_task_change(store):
    lim = Limbo(store, EMB, config=CFG)
    m = stm_for("rover", ["check the poster"])
    lim.preload(m, 10_000)
    lim.pin("K")
    assert "K" in ids(lim) and lim.entries[0].node_id == "K" and lim.pinned == ("K",)
    m.focus("s0")
    rep = lim.refocus(m, 10_000)
    assert "K" in ids(lim)
    small = lim.refocus(m, 25)
    assert set(small.evicted) == set(rep.loaded) - set(small.loaded)
    lim.preload(stm_for("poster"), 10_000)
    assert lim.pinned == () and "P" in ids(lim) and lim.entries[0].node_id == "P"
    assert all("pin" not in e.reasons for e in lim.entries)
    lim.unpin("never-pinned")
    with pytest.raises(NotFound):
        lim.pin("ghost")


def test_f_refocus_changes_cluster(store):
    lim = Limbo(store, EMB, config=CFG)
    m = stm_for("rover", ["make the poster"])
    m2 = stm_for("rover", ["make the poster"])
    lim.preload(m, 10_000)
    before = lim.candidates(m2)
    m.focus("s0")
    lim.refocus(m, 10_000)
    after = {e.node_id: e.score for e in lim.candidates(m)}
    before = {e.node_id: e.score for e in before}
    assert after["P"] > before["P"]
    assert "Q" in ids(lim)


def test_f_refocus_changes_loaded_under_tight_budget(store):
    lim = Limbo(store, EMB, config=CFG)
    m = stm_for("rover", ["make the poster"])
    lim.preload(m, 60)
    first = lim.node_ids
    m.focus("s0")
    rep = lim.refocus(m, 60)
    assert lim.node_ids[0] == "P" and lim.node_ids != first and rep.evicted


def test_g_access_log(store):
    lim = Limbo(store, EMB, config=CFG)
    m = stm_for("rover", ["make the poster"])
    lim.preload(m, 10_000)
    for nid in lim.node_ids:
        hist = store.access_history(nid)
        assert [(h.reason, h.task_id) for h in hist] == [(AccessReason.PRELOAD, m.task.id)]
    old = set(lim.node_ids)
    m.focus("s0")
    lim.refocus(m, 10_000)
    # refocus logs only newly loaded ids: every id still has exactly one PRELOAD event
    for nid in set(lim.node_ids) | old:
        assert len(store.access_history(nid)) == 1


def test_h_deterministic(clock):
    out = []
    for _ in range(2):
        s = build(clock)
        lim = Limbo(s, EMB, config=LimboConfig(seed_k=4, text_seed_k=3))
        lim.preload(stm_for("rover", ["make the poster"]), 500)
        out.append((lim.render(), lim.entries))
    assert out[0][0] == out[1][0]
    assert [(e.node_id, e.score, e.reasons) for e in out[0][1]] == [
        (e.node_id, e.score, e.reasons) for e in out[1][1]
    ]


def test_i_errors(store):
    with pytest.raises(EmbedderMismatch):
        Limbo(store, HashingEmbedder(8))
    lim = Limbo(store, EMB, config=CFG)
    with pytest.raises(NoActiveTask):
        lim.preload(ShortTermMemory(), 100)
    with pytest.raises(NoActiveTask):
        lim.pin("A")


def test_text_seeds_and_refs(store):
    cfg = LimboConfig(seed_k=1, text_seed_k=3, use_graph=False, use_expand=False)
    m = ShortTermMemory()
    m.start(Task("t", "xthree", refs=("K",)))
    with_text = {e.node_id: e for e in Limbo(store, EMB, config=cfg).candidates(m)}
    no_text = {e.node_id: e for e in Limbo(store, EMB, config=replace(cfg, use_text=False))
               .candidates(m)}  # fmt: skip
    assert "ref" in with_text["K"].reasons and with_text["K"].score >= 1.0
    assert with_text["Q"].score == pytest.approx(no_text["Q"].score + cfg.w_text)


def test_task_nodes_never_preloaded(store):
    store.add_node(Node("old", NodeKind.TASK, "rover task", "rover"), EMB.embed(["rover"])[0])
    store.add_edge(Edge("u1", "old", "A", "used"))
    lim = Limbo(store, EMB, config=CFG)
    lim.preload(stm_for("rover"), 10_000)
    assert "old" not in ids(lim)
    lim.pin("old")
    assert "old" in ids(lim)


def test_report_fields(store):
    lim = Limbo(store, EMB, config=CFG)
    rep = lim.preload(stm_for("rover"), 10_000)
    assert rep.task_id == "t-rover" and rep.loaded == lim.node_ids
    assert rep.candidates >= len(rep.loaded) and rep.elapsed_ms >= 0 and rep.evicted == ()


@pytest.mark.parametrize("budget", [20, 60, 150, 100_000])
def test_v2_backfill_is_a_superset_of_v1(store, budget):
    v1 = Limbo(store, EMB, config=CFG)
    v2 = Limbo(store, EMB, config=replace(CFG, backfill_k=50))
    m = stm_for("rover", ["make the poster"])
    v1.preload(m, budget)
    v2.preload(m, budget)
    assert v2.node_ids[: len(v1.node_ids)] == v1.node_ids  # v1 entries unchanged, same order
    assert v2.used_tokens <= budget
    extra = v2.entries[len(v1.entries) :]
    assert all(e.reasons == ("backfill",) for e in extra)


def test_v2_backfill_fills_leftover_budget(store):
    tight = replace(CFG, min_score=10.0)  # v1 keeps nothing above this score
    v1 = Limbo(store, EMB, config=tight)
    v2 = Limbo(store, EMB, config=replace(tight, backfill_k=50))
    v1.preload(stm_for("rover"), 10_000)
    v2.preload(stm_for("rover"), 10_000)
    assert v1.node_ids == ()
    assert "A" in v2.node_ids and v2.used_tokens > 0


def test_v2_seed_tokens_scale_with_budget(store):
    lim = Limbo(store, EMB, config=replace(CFG, seed_k=1, seed_tokens=100))
    assert lim._seed_k(50) == 1 and lim._seed_k(1_000) == 10 and lim._seed_k(None) == 1
    v1 = Limbo(store, EMB, config=replace(CFG, seed_k=1))
    assert v1._seed_k(1_000_000) == 1
