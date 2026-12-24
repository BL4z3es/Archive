"""MCP over Streamable HTTP (T-129, ADR-0019): auth, lifecycle, tools, sessions."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from archive.service.config import Settings
from archive.service.daemon import serve
from archive.service.mcp_http import McpHandler

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@pytest.fixture
def daemon(tmp_path):
    settings = Settings(home=tmp_path / "home", embedder="hashing")
    box, ready = {}, threading.Event()

    def on_ready(server):
        box["server"] = server
        ready.set()

    t = threading.Thread(target=serve, args=(settings,), kwargs={"on_ready": on_ready}, daemon=True)
    t.start()
    assert ready.wait(10)
    server = box["server"]
    assert server.engine.ready.wait(30)
    yield f"http://127.0.0.1:{server.server_address[1]}", server.token
    server.shutdown()
    t.join(10)


def _post(url, body, *, token=None, sid=None, headers=None):
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if sid:
        h["Mcp-Session-Id"] = sid
    h.update(headers or {})
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method="POST", headers=h)
    with _OPENER.open(req, timeout=30) as resp:
        raw = resp.read()
        return resp.status, (json.loads(raw) if raw else None), resp.headers


def _rpc(method, rid=1, **params):
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def test_full_lifecycle_over_http(daemon):
    base, token = daemon
    url = f"{base}/mcp"
    st, init, hdr = _post(url, _rpc("initialize", protocolVersion="2025-06-18",
                                     capabilities={}, clientInfo={"name": "t", "version": "0"}),
                          token=token)  # fmt: skip
    assert st == 200
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert init["result"]["serverInfo"]["name"] == "archive"
    assert "task_start" in init["result"]["instructions"]
    sid = hdr["Mcp-Session-Id"]
    assert sid

    st, body, _ = _post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                        token=token, sid=sid)  # fmt: skip
    assert st == 202 and body is None

    _, tools, _ = _post(url, _rpc("tools/list", 2), token=token, sid=sid)
    names = {t["name"] for t in tools["result"]["tools"]}
    assert {"task_start", "memory_remember", "ltm_search", "code_index"} <= names
    assert all("inputSchema" in t for t in tools["result"]["tools"])

    _, r, _ = _post(url, _rpc("tools/call", 3, name="memory_remember",
                              arguments={"label": "Deploy host", "text": "VPS behind Caddy"}),
                    token=token, sid=sid)  # fmt: skip
    assert r["result"]["isError"] is False
    assert r["result"]["content"][0]["text"].startswith("ok")

    # the graph is shared: another MCP session finds it
    _, r, _ = _post(url, _rpc("tools/call", 4, name="ltm_search", arguments={"query": "Caddy"}),
                    token=token, sid="other")  # fmt: skip
    assert "Deploy host" in r["result"]["content"][0]["text"]

    # a task belongs to its MCP session only
    _post(url, _rpc("tools/call", 5, name="task_start",
                    arguments={"title": "Ship MCP", "steps": ["Write", "Test"]}),
          token=token, sid=sid)  # fmt: skip
    _, mine, _ = _post(url, _rpc("tools/call", 6, name="task_context", arguments={}),
                       token=token, sid=sid)  # fmt: skip
    _, theirs, _ = _post(url, _rpc("tools/call", 7, name="task_context", arguments={}),
                         token=token, sid="other")  # fmt: skip
    assert "Ship MCP" in mine["result"]["content"][0]["text"]
    assert "Ship MCP" not in theirs["result"]["content"][0]["text"]

    _, err, _ = _post(url, _rpc("tools/call", 8, name="no_such_tool", arguments={}), token=token)
    assert err["result"]["isError"] is True

    _, bad, _ = _post(url, _rpc("nope/nope", 9), token=token)
    assert bad["error"]["code"] == -32601


def test_auth_token_in_path_and_get(daemon):
    base, token = daemon
    with pytest.raises(urllib.error.HTTPError) as e:
        _post(f"{base}/mcp", _rpc("ping"))
    assert e.value.code == 401
    with pytest.raises(urllib.error.HTTPError) as e:
        _post(f"{base}/mcp/wrong-token", _rpc("ping"))
    assert e.value.code == 401
    st, body, _ = _post(f"{base}/mcp/{token}", _rpc("ping"))
    assert st == 200 and body["result"] == {}

    req = urllib.request.Request(f"{base}/mcp", headers={"Authorization": f"Bearer {token}"})
    with pytest.raises(urllib.error.HTTPError) as e:
        _OPENER.open(req, timeout=5)
    assert e.value.code == 405


def test_bad_json_batch_and_foreign_origin(daemon):
    base, token = daemon
    with pytest.raises(urllib.error.HTTPError) as e:
        _post(f"{base}/mcp", b"{not json", token=token)
    assert e.value.code == 400
    st, out, _ = _post(f"{base}/mcp", [_rpc("ping", 1), _rpc("ping", 2)], token=token)
    assert st == 200 and [r["id"] for r in out] == [1, 2]
    with pytest.raises(urllib.error.HTTPError) as e:
        _post(f"{base}/mcp", _rpc("ping"), token=token, headers={"Origin": "https://evil.example"})
    assert e.value.code == 403


def test_handler_session_routing():
    seen = []

    def call(session, tool, args, client):
        seen.append((session, tool, args))
        return "ok"

    h = McpHandler(lambda: [], call, "0")
    h.handle(_rpc("tools/call", name="ltm_search", arguments={"query": "x"}), None)
    h.handle(_rpc("tools/call", name="ltm_search", arguments={"query": "x"}), "abc")
    assert [s for s, _, _ in seen] == ["mcp:remote", "mcp:abc"]
    assert seen[1][2] == {"query": "x"}
    r, _ = h.handle(_rpc("initialize", protocolVersion="1999-01-01"), None)
    assert r["result"]["protocolVersion"] == "2025-06-18"


def test_error_reply_closes_kept_alive_connection(daemon):
    """A 401 leaves the body unread; the next request on that connection must not 501."""
    import http.client

    base, token = daemon
    port = int(base.rsplit(":", 1)[1])
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    body = json.dumps(_rpc("ping")).encode()
    conn.request("POST", "/mcp", body=body, headers={"Content-Type": "application/json"})
    r = conn.getresponse()
    r.read()
    assert r.status == 401 and r.getheader("Connection") == "close"
    # http.client reconnects after Connection: close, as a proxy does
    conn.request("POST", "/mcp", body=body,
                 headers={"Content-Type": "application/json",
                          "Authorization": f"Bearer {token}"})  # fmt: skip
    r = conn.getresponse()
    assert r.status == 200 and json.loads(r.read())["result"] == {}
    conn.close()


def test_mcp_replies_are_really_chunked(daemon):
    """T-133: MCP replies use real chunked framing (a proxy mangled Content-Length ones)."""
    import socket

    base, token = daemon
    host, port = base.removeprefix("http://").split(":")
    body = json.dumps(_rpc("tools/list")).encode()
    with socket.create_connection((host, int(port)), timeout=10) as s:
        s.sendall(
            b"POST /mcp HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
            + f"Authorization: Bearer {token}\r\nContent-Length: {len(body)}\r\n".encode()
            + b"Connection: close\r\n\r\n"
            + body
        )
        raw = b""
        while chunk := s.recv(65536):
            raw += chunk
    head, _, rest = raw.partition(b"\r\n\r\n")
    assert b"transfer-encoding: chunked" in head.lower() and b"content-length" not in head.lower()
    out, pos = b"", 0
    while True:
        end = rest.index(b"\r\n", pos)
        size = int(rest[pos:end], 16)
        if size == 0:
            break
        out += rest[end + 2 : end + 2 + size]
        pos = end + 2 + size + 2
    assert len(json.loads(out)["result"]["tools"]) >= 17
