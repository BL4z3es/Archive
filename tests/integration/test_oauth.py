"""OAuth 2.1 for Claude Desktop and claude.ai connectors (T-132, ADR-0021)."""

import base64
import hashlib
import json
import secrets
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from archive.service.config import Settings
from archive.service.daemon import serve

PROXY = {"Host": "mcp.example.com", "X-Forwarded-Proto": "https", "X-Forwarded-Prefix": "/archive"}
BASE = "https://mcp.example.com/archive"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


@pytest.fixture
def daemon(tmp_path):
    settings = Settings(home=tmp_path / "home", embedder="hashing", token="owner-token-123")
    box, ready = {}, threading.Event()

    def on_ready(server):
        box["server"] = server
        ready.set()

    t = threading.Thread(target=serve, args=(settings,), kwargs={"on_ready": on_ready}, daemon=True)
    t.start()
    assert ready.wait(10)
    server = box["server"]
    assert server.engine.ready.wait(30)
    yield f"http://127.0.0.1:{server.server_address[1]}", tmp_path / "home"
    server.shutdown()
    t.join(10)


def _req(url, *, method="GET", data=None, form=None, headers=None, proxy=True):
    h = dict(PROXY) if proxy else {}
    h.update(headers or {})
    body = None
    if form is not None:
        body = urllib.parse.urlencode(form).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    elif data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with _OPENER.open(req, timeout=15) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def _pkce():
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _rpc(base, token, method="tools/list"):
    return _req(f"{base}/mcp", method="POST", data={"jsonrpc": "2.0", "id": 1, "method": method},
                headers={"Authorization": f"Bearer {token}"})  # fmt: skip


def _login(base, password="owner-token-123"):
    st, _, body = _req(f"{base}/oauth/register", method="POST",
                       data={"redirect_uris": [CALLBACK], "token_endpoint_auth_method": "none",
                             "client_name": "Claude"})  # fmt: skip
    assert st == 201
    client = json.loads(body)["client_id"]
    verifier, challenge = _pkce()
    q = {"response_type": "code", "client_id": client, "redirect_uri": CALLBACK, "state": "s1",
         "code_challenge": challenge, "code_challenge_method": "S256",
         "resource": f"{BASE}/mcp"}  # fmt: skip
    st, _, page = _req(f"{base}/oauth/authorize?{urllib.parse.urlencode(q)}")
    assert st == 200 and b"Archive token" in page and f"{BASE}/oauth/authorize".encode() in page
    st, hdr, _ = _req(f"{base}/oauth/authorize", method="POST",
                      form={**q, "decision": "approve", "password": password})  # fmt: skip
    return client, verifier, st, hdr


def test_unauthorized_mcp_points_to_the_metadata(daemon):
    base, _ = daemon
    st, hdr, _ = _req(
        f"{base}/mcp", method="POST", data={"jsonrpc": "2.0", "id": 1, "method": "ping"}
    )
    assert st == 401
    assert (
        f'resource_metadata="{BASE}/.well-known/oauth-protected-resource/mcp"'
        in hdr["WWW-Authenticate"]
    )
    st, _, body = _req(f"{base}/.well-known/oauth-protected-resource/mcp")
    meta = json.loads(body)
    assert meta["resource"] == f"{BASE}/mcp" and meta["authorization_servers"] == [BASE]
    st, _, body = _req(f"{base}/.well-known/oauth-authorization-server")
    asm = json.loads(body)
    assert asm["issuer"] == BASE and asm["token_endpoint"] == f"{BASE}/oauth/token"
    assert asm["code_challenge_methods_supported"] == ["S256"]
    # plain http to a public host: no OAuth offered
    st, _, _ = _req(f"{base}/.well-known/oauth-authorization-server",
                    headers={"X-Forwarded-Proto": "http"})  # fmt: skip
    assert st == 404


def test_full_flow_refresh_and_reuse(daemon):
    base, home = daemon
    client, verifier, st, hdr = _login(base, password="wrong")
    assert st == 401
    client, verifier, st, hdr = _login(base)
    assert st == 303
    loc = urllib.parse.urlsplit(hdr["Location"])
    params = dict(urllib.parse.parse_qsl(loc.query))
    assert (
        hdr["Location"].startswith(CALLBACK) and params["state"] == "s1" and params["iss"] == BASE
    )
    token_form = {"grant_type": "authorization_code", "code": params["code"], "client_id": client,
                  "redirect_uri": CALLBACK, "code_verifier": verifier}  # fmt: skip
    st, _, body = _req(
        f"{base}/oauth/token", method="POST", form={**token_form, "code_verifier": "x" * 50}
    )
    assert st == 400  # wrong verifier; the code is now spent
    client, verifier, st, hdr = _login(base)
    code = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(hdr["Location"]).query))["code"]
    form = {**token_form, "code": code, "client_id": client, "code_verifier": verifier}
    st, _, body = _req(f"{base}/oauth/token", method="POST", form=form)
    assert st == 200
    tok = json.loads(body)
    st, _, body = _rpc(base, tok["access_token"])
    assert st == 200 and "memory_remember" in body.decode()
    # the token is bound to its address
    elsewhere = {"Authorization": f"Bearer {tok['access_token']}", "Host": "other.example.com"}
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    st, _, _ = _req(f"{base}/mcp", method="POST", data=ping, headers=elsewhere)
    assert st == 401
    # refresh rotates; using the old refresh token again ends the grant
    rf = {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": client}
    st, _, body = _req(f"{base}/oauth/token", method="POST", form=rf)
    assert st == 200
    new = json.loads(body)
    assert _rpc(base, new["access_token"])[0] == 200
    st, _, _ = _req(f"{base}/oauth/token", method="POST", form=rf)
    assert st == 400
    assert _rpc(base, new["access_token"])[0] == 401
    # only hashes are stored
    stored = (home / "oauth.json").read_text()
    assert tok["access_token"] not in stored and new["refresh_token"] not in stored


def test_registration_gate_and_static_token(daemon):
    base, _ = daemon
    for uri in ("https://evil.example/cb", "http://evil.example/cb", "javascript:alert(1)"):
        st, _, _ = _req(f"{base}/oauth/register", method="POST", data={"redirect_uris": [uri]})
        assert st == 400, uri
    for uri in ("http://127.0.0.1:5555/callback", "claude://oauth/callback"):
        st, _, _ = _req(f"{base}/oauth/register", method="POST", data={"redirect_uris": [uri]})
        assert st == 201, uri
    assert _rpc(base, "owner-token-123")[0] == 200  # the fixed token still works
