"""The approved contract rules over HTTP, at their defaults and after a live change (T-027)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import psycopg
import pytest

from archive import Archive, policy
from archive.api.app import create_app
from archive.contracts import ForgetRequest, Learning, VerifiedOutcome
from archive.embed import FakeEmbedder
from archive.errors import ValidationFailed
from archive.forget import core as forget_core
from archive.worker import Worker

TOKEN = "policy-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
NOW = datetime.now(UTC).isoformat()
EPISODE = {"occurred_at": NOW, "source": "user", "actor": "user"}


def wipe(settings) -> None:
    with psycopg.connect(settings.dsn(settings.control_db), autocommit=True) as c:
        c.execute("DELETE FROM policy")
        c.execute("DELETE FROM policy_history")
    policy.clear_cache()


@pytest.fixture
async def archive(test_settings):
    a = await Archive.connect(test_settings, embedder=FakeEmbedder(32))
    wipe(test_settings)
    policy.bind(test_settings)
    yield a
    wipe(test_settings)
    policy.bind(None)
    await a.close()


@pytest.fixture
async def client(test_settings, archive):
    settings = test_settings.model_copy(update={"service_tokens": TOKEN})
    app = create_app(settings, archive=archive, workers=0)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://a.test") as c:
            yield c


async def change(settings, key, value):
    await policy.set_value(key, value, changed_by="test", reason="live change", settings=settings)


def databases(settings) -> set[str]:
    with psycopg.connect(settings.dsn("postgres")) as c:
        rows = c.execute(
            "SELECT datname FROM pg_database WHERE starts_with(datname, %s)",
            (settings.db_prefix + "_p_",),
        ).fetchall()
    return {r[0] for r in rows}


async def person(client, pid: str) -> str:
    """Provision `pid` with a write and return its id."""
    r = await client.post(
        f"/v1/persons/{pid}/episodes", headers=AUTH, json={**EPISODE, "content": "hello"}
    )
    assert r.status_code == 201, r.text
    return pid


def fresh() -> str:
    return "pol-" + uuid4().hex[:10]


def refused(r: httpx.Response, *needles: str) -> None:
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["error"] == "validation_failed"
    for n in needles:
        assert n in body["message"], body


# ---------------------------------------------------------------- size limits ---


def episode(n):
    return "/episodes", {**EPISODE, "content": "x" * n}


def outcome(n):
    return "/outcomes", {
        "outcome_id": uuid4().hex,
        "verified_by": "user",
        "occurred_at": NOW,
        "summary": "s" * n,
        "learnings": [],
    }


def recall_chars(n):
    return "/recall", {"text": "a" * n}


def recall_words(n):
    return "/recall", {"text": " ".join(["w"] * n)}


def recall_budget(n):
    return "/recall", {"text": "tea", "token_budget": n}


def ws_budget(n):
    return "/working-sets", {"task_id": "t-" + uuid4().hex[:6], "token_budget": n}


def ws_ttl(n):
    return "/working-sets", {"task_id": "t-" + uuid4().hex[:6], "ttl_seconds": n}


def rehydrate_budget(n):
    return "/rehydrate", {"task_id": "nothing", "token_budget": n}


CASES = [  # builder, policy key, default limit, small limit set live
    (episode, "limits.episode_content_chars", 65536, 20),
    (outcome, "limits.outcome_summary_chars", 65536, 20),
    (recall_chars, "limits.recall_text_chars", 2048, 20),
    (recall_words, "limits.recall_words", 64, 3),
    (recall_budget, "limits.token_budget_max", 200000, 500),
    (ws_budget, "limits.token_budget_max", 200000, 500),
    (rehydrate_budget, "limits.token_budget_max", 200000, 500),
    (ws_ttl, "limits.ttl_seconds_max", 2592000, 1000),
]


@pytest.mark.parametrize("case", CASES, ids=[c[1] + ":" + c[0].__name__ for c in CASES])
async def test_limit_at_default_and_after_live_change(client, test_settings, case):
    build, key, default, small = case
    pid = await person(client, fresh())
    base = f"/v1/persons/{pid}"

    path, body = build(default + 1)
    refused(await client.post(base + path, headers=AUTH, json=body), key, str(default))

    path, body = build(default)  # exactly at the limit is accepted (never a 422 on size)
    r = await client.post(base + path, headers=AUTH, json=body)
    assert r.status_code != 422 and r.status_code < 500, r.text

    await change(test_settings, key, small)
    path, body = build(small + 1)
    refused(await client.post(base + path, headers=AUTH, json=body), key, str(small))
    path, body = build(small)
    r = await client.post(base + path, headers=AUTH, json=body)
    assert r.status_code != 422 and r.status_code < 500, r.text

    await change(test_settings, key, default * 10)  # raised again: the big one now passes
    path, body = build(default + 1)
    r = await client.post(base + path, headers=AUTH, json=body)
    assert r.status_code != 422 and r.status_code < 500, r.text


async def test_oversize_message_never_echoes_the_input(client):
    pid = await person(client, fresh())
    secret = "private-" * 9000
    r = await client.post(
        f"/v1/persons/{pid}/episodes", headers=AUTH, json={**EPISODE, "content": secret}
    )
    refused(r, "limits.episode_content_chars")
    assert "private-" not in r.text


async def test_oversize_never_provisions(client, test_settings):
    pid = fresh()
    before = databases(test_settings)
    path, body = episode(65537)
    refused(await client.post(f"/v1/persons/{pid}{path}", headers=AUTH, json=body))
    assert databases(test_settings) == before


# -------------------------------------------------------------------- task ids ---


async def test_task_ids_default_rules(client):
    pid = await person(client, fresh())
    base = f"/v1/persons/{pid}"
    for bad in ("a/b", "/", ".", ".."):
        refused(
            await client.post(base + "/working-sets", headers=AUTH, json={"task_id": bad}),
            "task id",
        )
    refused(
        await client.post(
            base + "/working-sets", headers=AUTH, json={"task_id": "ok", "parent_task_id": "x/y"}
        ),
        "task id",
    )
    refused(
        await client.post(
            base + "/episodes", headers=AUTH, json={**EPISODE, "content": "c", "task_id": "a/b"}
        ),
        "task id",
    )
    path, body = outcome(5)
    refused(await client.post(base + path, headers=AUTH, json={**body, "task_id": ".."}))
    refused(await client.post(base + "/recall", headers=AUTH, json={"text": "t", "task_id": "."}))
    refused(
        await client.post(
            base + "/rehydrate", headers=AUTH, json={"task_id": "..", "token_budget": 10}
        )
    )
    signal = {"kind": "re_ask", "occurred_at": NOW, "task_id": "a/b"}
    refused(await client.post(base + "/signals", headers=AUTH, json=signal))
    ok = await client.post(base + "/working-sets", headers=AUTH, json={"task_id": "fine-1"})
    assert ok.status_code == 201


async def test_task_id_rules_change_live(client, test_settings):
    pid = await person(client, fresh())
    base = f"/v1/persons/{pid}"
    assert (
        await client.post(base + "/working-sets", headers=AUTH, json={"task_id": "reserved"})
    ).status_code == 201
    await change(test_settings, "ids.forbidden_task_ids", ["reserved"])
    r = await client.post(base + "/working-sets", headers=AUTH, json={"task_id": "reserved"})
    refused(r, "ids.forbidden_task_ids")
    refused(await client.get(base + "/working-sets/reserved", headers=AUTH))
    refused(await client.delete(base + "/working-sets/reserved", headers=AUTH))
    refused(
        await client.post(
            base + "/working-sets/reserved/items", headers=AUTH, json={"inline_text": "x"}
        )
    )
    assert (
        await client.post(base + "/working-sets", headers=AUTH, json={"task_id": "."})
    ).status_code == 201  # now allowed
    await change(test_settings, "ids.forbidden_task_id_chars", ["#", "?"])
    assert (
        await client.post(base + "/working-sets", headers=AUTH, json={"task_id": "a/b"})
    ).status_code == 201
    refused(
        await client.post(base + "/working-sets", headers=AUTH, json={"task_id": "q?x"}),
        "ids.forbidden_task_id_chars",
    )


# ------------------------------------------------------------ reads provision ---

READS = [
    ("GET", "/working-sets/t1", None),
    ("GET", "/consolidation/latest", None),
    ("GET", f"/jobs/{uuid4()}", None),
    ("GET", f"/entities/{uuid4()}", None),
    ("GET", "/entities?name=Ece", None),
    ("GET", f"/entities/{uuid4()}/neighbors", None),
    ("POST", "/recall", {"text": "tea"}),
    ("POST", "/rehydrate", {"task_id": "t1", "token_budget": 100}),
    ("POST", "/working-sets/t1/items", {"inline_text": "x"}),
    ("DELETE", "/working-sets/t1", None),
]

WRITES = [
    ("/episodes", {**EPISODE, "content": "hi"}, 201),
    (
        "/outcomes",
        {"outcome_id": "o1", "verified_by": "user", "occurred_at": NOW, "summary": "s"},
        202,
    ),
    ("/signals", {"kind": "re_ask", "occurred_at": NOW}, 201),
    ("/working-sets", {"task_id": "t1"}, 201),
    ("/consolidate", {}, 202),
    ("/forget", {"text_match": "Kars", "confirmed": True}, 202),
]


@pytest.mark.parametrize(
    ("method", "path", "body"), READS, ids=[f"{m} {p[:24]}" for m, p, _ in READS]
)
async def test_reads_for_an_unknown_person_are_404_and_create_nothing(
    client, test_settings, method, path, body
):
    pid = fresh()
    before = databases(test_settings)
    r = await client.request(method, f"/v1/persons/{pid}{path}", headers=AUTH, json=body)
    assert r.status_code == 404 and r.json()["error"] == "tenant_not_found", r.text
    assert pid not in r.text
    assert databases(test_settings) == before
    with psycopg.connect(test_settings.dsn(test_settings.control_db)) as c:
        assert c.execute(
            "SELECT count(*) FROM tenants WHERE person_id = %s", (pid,)
        ).fetchone() == (0,)


@pytest.mark.parametrize(("path", "body", "status"), WRITES, ids=[w[0] for w in WRITES])
async def test_writes_still_provision(client, test_settings, path, body, status):
    pid = fresh()
    before = databases(test_settings)
    r = await client.post(f"/v1/persons/{pid}{path}", headers=AUTH, json=body)
    assert r.status_code == status, r.text
    assert len(databases(test_settings) - before) == 1


async def test_reads_for_a_known_person_still_work(client):
    pid = await person(client, fresh())
    r = await client.get(f"/v1/persons/{pid}/consolidation/latest", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"] == "not_found"  # no run yet, tenant exists
    r = await client.post(f"/v1/persons/{pid}/recall", headers=AUTH, json={"text": "hello"})
    assert r.status_code == 200


async def test_reads_provision_switch_changes_live(client, test_settings):
    pid = fresh()
    before = databases(test_settings)
    r = await client.get(f"/v1/persons/{pid}/consolidation/latest", headers=AUTH)
    assert r.json()["error"] == "tenant_not_found"
    await change(test_settings, "tenancy.reads_provision", True)
    r = await client.get(f"/v1/persons/{pid}/consolidation/latest", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"] == "not_found"  # the person now exists
    assert len(databases(test_settings) - before) == 1
    await change(test_settings, "tenancy.reads_provision", False)
    r = await client.get(f"/v1/persons/{fresh()}/consolidation/latest", headers=AUTH)
    assert r.json()["error"] == "tenant_not_found"


# ----------------------------------------------------- job and entity routes ---


async def test_unknown_job_is_job_not_found(client):
    pid = await person(client, fresh())
    r = await client.get(f"/v1/persons/{pid}/jobs/{uuid4()}", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"] == "job_not_found"


async def test_entity_lookup_by_name_and_by_id(client, archive):
    pid = fresh()
    brain = await archive.for_person(pid)
    await brain.commit(
        VerifiedOutcome(
            outcome_id="e1",
            verified_by="user",
            occurred_at=NOW,
            summary="s",
            learnings=[
                Learning(
                    statement="Deniz Aydin lives in Ankara.",
                    subject="Deniz Aydin",
                    predicate="lives_in",
                    object="Ankara",
                )
            ],
        )
    )
    await Worker(archive).sweep_tenant(pid)
    base = f"/v1/persons/{pid}/entities"
    r = await client.get(base, params={"name": "deniz aydin"}, headers=AUTH)
    assert r.status_code == 200 and r.json()["canonical_name"] == "Deniz Aydin"
    eid = r.json()["id"]
    r = await client.get(f"{base}/{eid}", headers=AUTH)
    assert r.status_code == 200 and r.json()["id"] == eid
    r = await client.get(f"{base}/Deniz Aydin", headers=AUTH)
    refused(r, "?name=")
    assert (await client.get(base, headers=AUTH)).status_code == 422  # name is required
    r = await client.get(base, params={"name": "nobody"}, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"] == "not_found"
    r = await client.get(f"{base}/{uuid4()}", headers=AUTH)
    assert r.status_code == 404
    r = await client.get(f"{base}/{eid}/neighbors", headers=AUTH)
    assert r.status_code == 200


# ----------------------------------------------------------------- forget rules ---


async def memories(brain) -> int:
    async with brain.pool.connection() as c:
        return (await (await c.execute("SELECT count(*) FROM memories")).fetchone())[0]


async def seed(archive, pid: str, n: int, city: str = "Ankara"):
    brain = await archive.for_person(pid)
    for i in range(n):
        await brain.commit(
            VerifiedOutcome(
                outcome_id=f"s{i}",
                verified_by="user",
                occurred_at=NOW,
                summary=f"{city} note number {i}",
                learnings=[
                    Learning(
                        statement=f"Person{i} visited {city} trip{i}.",
                        subject=f"Person{i}",
                        predicate="visited",
                        object=city,
                    )
                ],
            )
        )
    await Worker(archive).sweep_tenant(pid)
    return brain


async def run_forget(brain, **kw):
    async with brain.pool.connection() as c:
        return await forget_core.run(c, ForgetRequest(confirmed=True, **kw))


async def test_forget_min_chars_and_stopwords_default_and_live(client, test_settings):
    pid = await person(client, fresh())
    url = f"/v1/persons/{pid}/forget"
    body = {"confirmed": True}
    refused(
        await client.post(url, headers=AUTH, json={**body, "text_match": "ab"}),
        "at least 3",
        "forget.min_chars",
    )
    for word in ("The", "için", "BU", "daha", "çok"):
        refused(
            await client.post(url, headers=AUTH, json={**body, "text_match": word}),
            "forget.stopwords" if len(word) >= 3 else "forget.min_chars",
        )
    assert (
        await client.post(url, headers=AUTH, json={**body, "text_match": "Kars"})
    ).status_code == 202

    await change(test_settings, "forget.min_chars", 2)
    assert (
        await client.post(url, headers=AUTH, json={**body, "text_match": "ab"})
    ).status_code == 202
    await change(test_settings, "forget.stopwords", [])
    assert (
        await client.post(url, headers=AUTH, json={**body, "text_match": "the"})
    ).status_code == 202
    await change(test_settings, "forget.stopwords", ["kars"])
    refused(
        await client.post(url, headers=AUTH, json={**body, "text_match": "Kars"}),
        "forget.stopwords",
    )
    await change(test_settings, "forget.min_chars", 3)
    refused(await client.post(url, headers=AUTH, json={**body, "text_match": "ab"}))


async def test_forget_max_memories_refused_with_the_count(archive, client, test_settings):
    pid = fresh()
    brain = await seed(archive, pid, 3)
    async with brain.pool.connection() as c:
        pattern = forget_core.word_pattern("ankara")
        hit = len(await forget_core.text_matched_memories(c, "ankara", pattern))
    assert hit >= 3
    url = f"/v1/persons/{pid}/forget"
    await change(test_settings, "forget.max_memories_per_text_match", hit - 1)
    r = await client.post(url, headers=AUTH, json={"text_match": "Ankara", "confirmed": True})
    refused(r, f"matches {hit} memories", f"limit is {hit - 1}", "max_memories_per_text_match")
    assert "Ankara" not in r.text
    before = await memories(brain)
    with pytest.raises(ValidationFailed, match=f"matches {hit} memories"):  # the job re-checks
        await run_forget(brain, text_match="Ankara")
    assert await memories(brain) == before  # nothing deleted
    await change(test_settings, "forget.max_memories_per_text_match", hit)
    r = await client.post(url, headers=AUTH, json={"text_match": "Ankara", "confirmed": True})
    assert r.status_code == 202


async def test_forget_whole_words_switch(archive, test_settings):
    brain = await seed(archive, fresh(), 2, city="Ankara")
    before = await memories(brain)
    await run_forget(brain, text_match="Ank")  # whole words (default): "Ank" is not a word here
    assert await memories(brain) == before
    await change(test_settings, "forget.whole_words", False)
    await run_forget(brain, text_match="Ank")  # substring now matches "Ankara"
    assert await memories(brain) < before


# ------------------------------------------------------------- admin routes ---


async def test_admin_list_put_and_history(client, test_settings):
    r = await client.get("/v1/admin/policy", headers=AUTH)
    assert r.status_code == 200
    rows = {e["key"]: e for e in r.json()["policy"]}
    assert rows["limits.recall_words"]["value"] == 64 and rows["limits.recall_words"]["is_default"]
    assert rows["tenancy.reads_provision"]["value"] is False
    assert len(rows) == len(policy.REGISTRY)

    r = await client.put(
        "/v1/admin/policy/limits.recall_words", headers=AUTH, json={"value": 4, "reason": "tighten"}
    )
    assert r.status_code == 200 and r.json() == {
        "key": "limits.recall_words",
        "old": 64,
        "new": 4,
        "changed": True,
    }
    pid = await person(client, fresh())
    refused(
        await client.post(f"/v1/persons/{pid}/recall", headers=AUTH, json={"text": "a b c d e"}),
        "limits.recall_words",
    )
    [h] = await policy.history("limits.recall_words", settings=test_settings)
    assert (h.changed_by, h.reason, h.old_value, h.new_value) == ("api", "tighten", 64, 4)
    r = await client.get("/v1/admin/policy", headers=AUTH)
    row = next(e for e in r.json()["policy"] if e["key"] == "limits.recall_words")
    assert row["value"] == 4 and row["default"] == 64 and not row["is_default"]


async def test_admin_put_refusals_and_auth(client, test_settings):
    put = "/v1/admin/policy/"
    refused(
        await client.put(put + "limits.nope", headers=AUTH, json={"value": 1, "reason": "r"}),
        "unknown policy key",
    )
    refused(
        await client.put(
            put + "limits.recall_words", headers=AUTH, json={"value": "8", "reason": "r"}
        ),
        "integer",
    )
    refused(await client.put(put + "limits.recall_words", headers=AUTH, json={"value": 8}))
    refused(
        await client.put(
            put + "limits.recall_words", headers=AUTH, json={"value": 8, "reason": ""}
        ),
        "reason",
    )
    assert await policy.history(settings=test_settings) == []
    bare = {"value": 8, "reason": "r"}
    assert (await client.put(put + "limits.recall_words", json=bare)).status_code == 401
    assert (await client.get("/v1/admin/policy")).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert (
        await client.put(put + "limits.recall_words", headers=bad, json=bare)
    ).status_code == 401
