"""Connect page pairing store (T-131, ADR-0020)."""

import pytest

from archive.service.connect import PAGE, ConnectError, PairingStore, handle, norm_code


def test_code_shape_and_normalising():
    p = PairingStore().new()
    assert len(p.code) == 9 and p.code[4] == "-"
    assert norm_code(p.code.lower().replace("-", " ")) == p.code
    assert norm_code("bad") == ""


def test_remote_choice_is_delivered_once_with_the_token():
    s = PairingStore()
    p = s.new()
    assert s.poll(p.code, p.secret)["state"] == "waiting"
    s.choose(p.code, {"mode": "remote", "url": "https://x.example/archive/mcp", "token": "tok"})
    first = s.poll(p.code, p.secret)
    assert first["token"] == "tok" and first["url"] == "https://x.example/archive/mcp"
    second = s.poll(p.code, p.secret)
    assert "token" not in second and second["state"] == "working"
    assert "token" not in s.get(p.code).public()


def test_choice_validation_and_single_choice():
    s = PairingStore()
    p = s.new()
    for bad in ({"mode": "x"}, {"mode": "remote", "url": "ftp://x", "token": "t"},
                {"mode": "remote", "url": "https://x", "token": "has space"}):  # fmt: skip
        with pytest.raises(ConnectError):
            s.choose(p.code, bad)
    s.choose(p.code, {"mode": "local"})
    with pytest.raises(ConnectError) as exc:
        s.choose(p.code, {"mode": "local"})
    assert exc.value.status == 409


def test_failed_result_reopens_the_choice():
    s = PairingStore()
    p = s.new()
    s.choose(p.code, {"mode": "remote", "url": "https://x", "token": "t"})
    s.poll(p.code, p.secret)
    s.result(p.code, p.secret, {"ok": False, "message": "401"})
    assert s.get(p.code).public()["state"] == "waiting"
    s.choose(p.code, {"mode": "local"})
    s.poll(p.code, p.secret)
    s.result(p.code, p.secret, {"ok": None, "message": "installing"})
    assert s.get(p.code).state == "working"
    s.result(p.code, p.secret, {"ok": True, "message": "ok", "url": "http://127.0.0.1:1/mcp"})
    assert s.get(p.code).public()["state"] == "done"


def test_secret_expiry_and_cap():
    now = [0.0]
    s = PairingStore(ttl=10, cap=2, clock=lambda: now[0])
    p = s.new()
    with pytest.raises(ConnectError) as exc:
        s.poll(p.code, "wrong")
    assert exc.value.status == 403
    s.new()
    with pytest.raises(ConnectError) as exc:
        s.new()
    assert exc.value.status == 503
    now[0] = 11
    with pytest.raises(ConnectError):
        s.get(p.code)
    s.new()  # expired ones were swept


def test_routes():
    s = PairingStore()
    assert handle(s, "GET", "/connect?code=X", {}, None) == (200, PAGE)
    st, new = handle(s, "POST", "/connect/new", {}, {})
    assert st == 200 and new["secret"]
    st, out = handle(s, "GET", f"/connect/s/{new['code']}/poll", {}, None)
    assert st == 403
    st, out = handle(s, "GET", f"/connect/s/{new['code']}/poll",
                     {"X-Connect-Secret": new["secret"]}, None)  # fmt: skip
    assert st == 200 and out["state"] == "waiting"
    assert handle(s, "GET", "/connect/nope", {}, None)[0] == 404
