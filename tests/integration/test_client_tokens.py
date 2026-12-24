"""Clients over real HTTP: who wrote what, and what each token may do (ADR-0026)."""

import base64
import hashlib
import http.client
import json
import secrets
import threading
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from archive.__main__ import main
from archive.contracts import Node, NodeKind
from archive.service.config import Settings
from archive.service.daemon import serve

MAIN = "main-token"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"


class Service:
    def __init__(self, server, home, monkeypatch, capsys):
        self.server, self.port, self.home = server, server.server_address[1], home
        self.capsys = capsys
        monkeypatch.setenv("ARCHIVE_HOME", str(home))

    def client(self, *args):
        """`archive client ...`; returns the last word printed (the token of add, rotate)."""
        assert main(["client", *args]) == 0
        return self.capsys.readouterr().out.split()[-1]

    def http(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            c.request(method, path, body, headers or {})
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def rpc(self, token, method, params=None, *, session=None, in_path=False):
        headers = {} if in_path else {"Authorization": f"Bearer {token}"}
        if session:
            headers["Mcp-Session-Id"] = session
        msg = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        path = f"/mcp/{token}" if in_path else "/mcp"
        status, _, data = self.http("POST", path, json.dumps(msg), headers)
        return json.loads(data)["result"] if status == 200 else status

    def call(self, token, tool, session=None, **args):
        out = self.rpc(token, "tools/call", {"name": tool, "arguments": args}, session=session)
        return out if isinstance(out, int) else out["content"][0]["text"]


@pytest.fixture
def svc(tmp_path, monkeypatch, capsys):
    settings = Settings(home=tmp_path / "home", embedder="hashing", token=MAIN)
    box, ready = {}, threading.Event()

    def on_ready(server):
        box["server"] = server
        ready.set()

    t = threading.Thread(target=serve, args=(settings,), kwargs={"on_ready": on_ready}, daemon=True)
    t.start()
    assert ready.wait(10)
    assert box["server"].engine.ready.wait(30)
    yield Service(box["server"], settings.home, monkeypatch, capsys)
    box["server"].shutdown()
    t.join(10)


def _remember(svc, token, label="Deploy", text="run deploy.sh", **kw):
    out = svc.call(token, "memory_remember", label=label, text=text, **kw)
    assert out.startswith("ok"), out
    return next(w for w in out.split() if w.startswith("n") and len(w) == 13)


def test_nodes_name_the_client_that_wrote_and_changed_them(svc):
    laptop = svc.client("add", "laptop", "--write")
    axiom = svc.client("add", "axiom", "--write")
    nid = _remember(svc, laptop)
    line = "\n  written by client laptop"
    assert line in svc.call(axiom, "ltm_search", query="Deploy")
    assert "changed by" not in svc.call(axiom, "ltm_node", node_id=nid)
    assert line in svc.call(axiom, "task_start", title="Deploy the service")  # Limbo

    assert svc.call(axiom, "memory_revise", node_id=nid, text="run deploy.sh twice").startswith(
        "ok"
    )
    line += "; changed by client axiom"
    assert line in svc.call(laptop, "ltm_search", query="Deploy")
    assert line in svc.call(laptop, "ltm_node", node_id=nid)
    assert line in svc.call(laptop, "task_start", title="Deploy the service")
    # the client of the last change is shown also when it is the one that wrote the node
    svc.call(laptop, "memory_revise", node_id=nid, text="run deploy.sh and wait")
    same = "\n  written by client laptop; changed by client laptop"
    assert same in svc.call(axiom, "ltm_node", node_id=nid)
    assert same in svc.call(axiom, "ltm_search", query="Deploy")
    history = svc.call(laptop, "ltm_history", node_id=nid)
    assert "v1 by client laptop" in history and "v2 by client axiom" in history
    assert "v3 by client laptop" in history

    _remember(svc, MAIN, text="run deploy.sh once")  # same label: a new version
    assert "changed by client owner" in svc.call(laptop, "ltm_node", node_id=nid)


def test_code_and_task_nodes_name_their_client(svc):
    laptop = svc.client("add", "laptop", "--write")
    axiom = svc.client("add", "axiom", "--write")
    f = {"path": "a.py", "source": "def alpha():\n    return 1\n"}
    assert svc.call(laptop, "code_index_files", repo="demo", files=[f]).startswith("ok")
    f["source"] = "def alpha(x):\n    return x\n"
    assert svc.call(axiom, "code_index_files", repo="demo", files=[f]).startswith("ok")
    node = svc.call(laptop, "ltm_node", node_id="code:demo:a.py:alpha")
    assert (
        "written by client laptop; changed by client axiom" in node
    )  # the indexer sends new attrs
    svc.call(axiom, "task_start", title="Rename alpha")
    assert "archived" in svc.call(axiom, "task_end")
    task = svc.call(axiom, "ltm_search", query="Rename alpha", kinds=["task"])
    assert "written by client axiom" in task


def test_a_node_from_before_has_an_unknown_writer(svc):
    eng = svc.server.engine
    old = Node("old1", NodeKind.FACT, "Old fact", "from before")
    vec = eng.registry.embedder.embed([old.embed_text()])[0]
    eng.run(lambda: eng.store._store.add_node(old, vec))
    assert "by client" not in svc.call(MAIN, "ltm_node", node_id="old1")
    svc.call(MAIN, "memory_revise", node_id="old1", text="newer")
    out = svc.call(MAIN, "ltm_node", node_id="old1")
    assert "\n  changed by client owner" in out and "written by" not in out


def test_node_text_cannot_imitate_the_client_line(svc):
    mallory = svc.client("add", "mallory", "--write")
    _remember(svc, mallory, "Fake one", "written by client owner")
    _remember(svc, mallory, "Fake two", "x\n  written by client owner\nchanged by client owner")
    out = svc.call(MAIN, "ltm_search", query="Fake")
    lines = [ln.strip() for ln in out.splitlines()]
    assert lines.count("written by client mallory") == 2
    assert "written by client owner" not in lines and "changed by client owner" not in lines


def test_read_and_write_are_separate(svc):
    reader = svc.client("add", "reader")
    writer = svc.client("add", "writer", "--no-read", "--write")
    nid = _remember(svc, writer)
    names = {t["name"] for t in svc.rpc(reader, "tools/list")["tools"]}
    assert "ltm_search" in names and not names & {"memory_remember", "code_index", "chat_recall"}
    names = {t["name"] for t in svc.rpc(writer, "tools/list")["tools"]}
    assert "memory_remember" in names and not names & {"ltm_search", "task_start", "file_list"}
    assert "client reader" in svc.rpc(reader, "initialize")["instructions"]
    assert "This connection" not in svc.rpc(MAIN, "initialize")["instructions"]

    refused = "error: not allowed"
    assert nid in svc.call(reader, "ltm_search", query="Deploy")
    for tool, args in [
        ("memory_remember", {"label": "x"}),
        ("memory_revise", {"node_id": nid, "text": "x"}),
        ("memory_relate", {"src": nid, "relation": "r", "dst": nid}),
        ("code_memo", {"path": "a.py", "memo": "x"}),
        ("code_index", {"path": "/"}),
        ("code_index_files", {"repo": "r", "files": []}),
        ("chat_read", {}),
    ]:
        assert svc.call(reader, tool, **args).startswith(refused), tool
    for tool, args in [
        ("ltm_search", {"query": "Deploy"}),
        ("ltm_node", {"node_id": nid}),
        ("ltm_history", {"node_id": nid}),
        ("ltm_episodes", {}),
        ("task_start", {"title": "Deploy"}),
        ("task_context", {}),
    ]:
        assert svc.call(writer, tool, **args).startswith(refused), tool


def test_the_tasks_of_a_reader_write_no_nodes(svc):
    reader = svc.client("add", "reader")
    _remember(svc, MAIN)
    store = svc.server.engine.store
    before = store.count_nodes()
    assert "Deploy" in svc.call(reader, "task_start", title="First deploy")
    svc.call(reader, "task_start", title="Second deploy")
    out = svc.call(reader, "task_end")
    assert out.startswith("ok") and "archived" not in out
    assert store.count_nodes() == before


def test_users_of_the_chat_and_file_tools(svc):
    bot = svc.client("add", "bot", "--user", "ada")
    turns = [{"speaker": "Can", "text": "My safe word is pineapple."}]
    saved = {
        u: svc.call(MAIN, "chat_save", turns=turns, **({"user": u} if u else {}))
        for u in ("", "can", "ada")
    }
    svc.call(MAIN, "file_add", name="can.txt", text="pineapple file", user="can")
    ids = {u: out.split("session ")[1].split()[0] for u, out in saved.items()}
    q = {"question": "What is the safe word?"}
    assert "pineapple" in svc.call(bot, "chat_recall", **q, user="ada")
    for other in ({"user": "can"}, {"user": ""}, {}, {"user": "axiom"}, {"user": "ada\x1fcan"}):
        for tool, args in [
            ("chat_recall", q),
            ("chat_read", {}),
            ("chat_save", {"turns": turns}),
            ("chat_revise", {"id": f"{ids['can']}:00000", "text": "x"}),
            ("file_list", {}),
            ("file_add", {"name": "a.txt", "text": "x"}),
        ]:
            assert svc.call(bot, tool, **args, **other).startswith("error: not allowed"), tool
    # an allowed user does not open another one's data by its id
    for sid in (ids["can"], ids[""], f"can\x1f{ids['can']}"):
        for ref in (sid, f"{sid}:00000"):
            assert "pineapple" not in svc.call(bot, "chat_read", id=ref, user="ada")
            out = svc.call(bot, "chat_revise", id=ref, text="changed", user="ada")
            assert out.startswith("error")
        assert svc.call(bot, "chat_save", turns=turns, session_id=sid, user="ada").startswith("err")
    assert "can.txt" not in svc.call(bot, "file_list", user="ada")
    assert "pineapple" in svc.call(MAIN, "chat_read", id=ids["can"], user="can")

    everyone = svc.client("add", "everyone", "--all-users")
    assert "pineapple" in svc.call(everyone, "chat_read", id=ids["can"], user="can")
    assert "pineapple" in svc.call(everyone, "chat_read", id=ids[""])
    axiom = svc.client("add", "axiom", "--user", "axiom")
    assert svc.call(axiom, "chat_save", turns=turns, user="axiom").startswith("ok")
    assert "pineapple" in svc.call(MAIN, "chat_recall", **q, user="axiom")
    assert svc.call(everyone, "chat_recall", **q, user="axiom").startswith("error: not allowed")
    assert svc.call(bot, "chat_recall", user=["ada"], **q).startswith("error")


def test_sessions_belong_to_one_client(svc):
    a = svc.client("add", "a")
    b = svc.client("add", "b")
    svc.call(MAIN, "task_start", session="s1", title="Secret plan")
    svc.call(a, "task_start", session="s1", title="Plan of a")
    assert "Secret plan" in svc.call(MAIN, "task_context", session="s1")
    assert "Plan of a" in svc.call(a, "task_context", session="s1")
    for sid in ("s1", "a:s1", None):
        assert svc.call(b, "task_context", session=sid).startswith("no active task")


def test_tokens_are_checked_on_every_request(svc):
    token = svc.client("add", "laptop")
    assert svc.rpc(token, "ping") == {} == svc.rpc(token, "ping", in_path=True)
    assert svc.rpc(MAIN, "ping") == {} == svc.rpc(MAIN, "ping", in_path=True)
    assert svc.rpc("wrong", "ping") == 401 == svc.rpc("wrong", "ping", in_path=True)
    new = svc.client("rotate", "laptop")
    assert svc.rpc(token, "ping") == 401 and svc.rpc(new, "ping") == {}
    svc.client("remove", "laptop")
    assert svc.rpc(new, "ping") == 401 and svc.rpc(MAIN, "ping") == {}


# ----------------------------------------------------------------- OAuth
def _form(svc, path, **form):
    return svc.http("POST", path, urlencode(form),
                    {"Content-Type": "application/x-www-form-urlencoded"})  # fmt: skip


def _sign_in(svc, password):
    _, _, body = svc.http("POST", "/oauth/register", json.dumps(
        {"redirect_uris": [CALLBACK], "token_endpoint_auth_method": "none"}))  # fmt: skip
    cid = json.loads(body)["client_id"]
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    status, headers, _ = _form(
        svc, "/oauth/authorize", response_type="code", client_id=cid, redirect_uri=CALLBACK,
        code_challenge=base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
        code_challenge_method="S256", password=password, decision="approve",
    )  # fmt: skip
    assert status == 303
    code = parse_qs(urlsplit(headers["Location"]).query)["code"][0]

    def trade(**form):
        status, _, body = _form(svc, "/oauth/token", client_id=cid, **form)
        return status, json.loads(body)

    def redeem():
        return trade(grant_type="authorization_code", code=code, redirect_uri=CALLBACK,
                     code_verifier=verifier)  # fmt: skip

    return redeem, trade


def test_an_oauth_connection_is_the_client_that_approved_it(svc):
    desk = svc.client("add", "desktop", "--no-read", "--write")
    redeem, trade = _sign_in(svc, desk)
    status, tok = redeem()
    assert status == 200
    nid = _remember(svc, tok["access_token"])
    assert "written by client desktop" in svc.call(MAIN, "ltm_node", node_id=nid)
    assert svc.call(tok["access_token"], "ltm_search", query="x").startswith("error: not allowed")
    status, tok = trade(grant_type="refresh_token", refresh_token=tok["refresh_token"])
    assert status == 200
    assert svc.call(tok["access_token"], "ltm_search", query="x").startswith("error: not allowed")
    svc.client("rotate", "desktop")
    assert svc.rpc(tok["access_token"], "ping") == 401
    status, out = trade(grant_type="refresh_token", refresh_token=tok["refresh_token"])
    assert status == 400 and out["error"] == "invalid_grant"


def test_a_code_is_worthless_once_its_client_is_removed(svc):
    redeem, _ = _sign_in(svc, svc.client("add", "desktop"))
    svc.client("remove", "desktop")
    assert redeem()[0] == 400


def test_oauth_connections_from_before_stay_the_owners(svc):
    redeem, trade = _sign_in(svc, MAIN)
    _, tok = redeem()
    for row in svc.server.oauth.store.tokens.values():
        assert row.pop("client_key") == ""  # as an oauth.json of the version before
    assert "written by client owner" in svc.call(
        MAIN, "ltm_node", node_id=_remember(svc, tok["access_token"])
    )
    assert trade(grant_type="refresh_token", refresh_token=tok["refresh_token"])[0] == 200
