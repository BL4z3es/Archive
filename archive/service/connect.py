"""Connect page: pairs a Claude Code plugin with an Archive server (T-131, ADR-0020).

The plugin cannot show a form, so it asks the server for a short pairing code and
opens this page in the browser. The person picks "Install locally" or "Connect"
(server URL and token). The plugin polls with a secret only it knows, receives the
choice, configures itself and reports back; the page shows the result.

| Route (no auth) | Who | Body / returns |
|---|---|---|
| `GET /connect` | browser | the page (`?code=ABCD-EFGH`) |
| `POST /connect/new` | plugin | `{}` -> `{code, secret, expires_in}` |
| `GET /connect/s/<code>` | page | `{state, mode, message, url}` (never the token) |
| `POST /connect/s/<code>/choose` | page | `{mode: "local"}` or `{mode: "remote", url, token}` |
| `GET /connect/s/<code>/poll` | plugin, `X-Connect-Secret` | the choice; the token only once |
| `POST /connect/s/<code>/result` | plugin, `X-Connect-Secret` | `{ok: true/false/null, message}` |

States: `waiting` (no choice yet) -> `chosen` -> `working` (plugin busy, ok null) ->
`done` or back to `waiting` with an error message (ok false, so the person can fix
the URL or token and try again). Pairings live in memory for `TTL` seconds; the
token is dropped as soon as the plugin has read it. Nothing here is logged or written
to disk. Stdlib only.
"""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any

TTL = 15 * 60
MAX_PAIRINGS = 500
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I
MAX_FIELD = 2048


def _code() -> str:
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def norm_code(code: str) -> str:
    raw = "".join(c for c in code.upper() if c in _ALPHABET)
    return f"{raw[:4]}-{raw[4:]}" if len(raw) == 8 else ""


@dataclass
class Pairing:
    code: str
    secret: str
    created: float
    state: str = "waiting"
    mode: str = ""
    url: str = ""
    token: str = ""
    message: str = ""
    delivered: bool = False
    events: list[str] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        return {"state": self.state, "mode": self.mode, "url": self.url,
                "message": self.message, "code": self.code}  # fmt: skip


class ConnectError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class PairingStore:
    """Thread-safe, in memory, size- and time-bounded."""

    def __init__(self, ttl: float = TTL, cap: int = MAX_PAIRINGS, clock=time.monotonic) -> None:
        self._ttl = ttl
        self._cap = cap
        self._clock = clock
        self._lock = threading.Lock()
        self._items: dict[str, Pairing] = {}

    def _sweep(self) -> None:
        now = self._clock()
        for k in [k for k, p in self._items.items() if now - p.created > self._ttl]:
            del self._items[k]

    def new(self) -> Pairing:
        with self._lock:
            self._sweep()
            if len(self._items) >= self._cap:
                raise ConnectError(503, "too many pending connections, try again in a minute")
            code = _code()
            while code in self._items:
                code = _code()
            p = Pairing(code, secrets.token_urlsafe(24), self._clock())
            self._items[code] = p
            return p

    def get(self, code: str) -> Pairing:
        with self._lock:
            self._sweep()
            p = self._items.get(norm_code(code))
            if p is None:
                raise ConnectError(
                    404, "this link expired or is unknown: run /archive:connect again"
                )
            return p

    def _owned(self, code: str, secret: str) -> Pairing:
        p = self.get(code)
        if not hmac.compare_digest(p.secret.encode(), (secret or "").encode()):
            raise ConnectError(403, "wrong secret")
        return p

    def choose(self, code: str, body: dict[str, Any]) -> Pairing:
        mode = str(body.get("mode", ""))
        url = str(body.get("url", "")).strip()
        token = str(body.get("token", "")).strip()
        if mode not in ("local", "remote"):
            raise ConnectError(400, "mode must be local or remote")
        if mode == "remote":
            if not url.startswith(("https://", "http://")) or len(url) > MAX_FIELD:
                raise ConnectError(400, "the server URL must start with https://")
            if not token or len(token) > MAX_FIELD or any(c.isspace() for c in token):
                raise ConnectError(400, "paste the token without spaces")
        with self._lock:
            p = self._items.get(norm_code(code))
            if p is None:
                raise ConnectError(404, "this link expired: run /archive:connect again")
            if p.state not in ("waiting",):
                raise ConnectError(409, "a choice was already made for this link")
            p.state, p.mode, p.message, p.delivered = "chosen", mode, "", False
            p.url, p.token = (url, token) if mode == "remote" else ("", "")
            return p

    def poll(self, code: str, secret: str) -> dict[str, Any]:
        p = self._owned(code, secret)
        with self._lock:
            if p.state != "chosen" or p.delivered:
                return p.public()
            token, p.token, p.delivered = p.token, "", True
            p.state = "working"
            p.message = "Your plugin received the choice and is setting itself up..."
            return {**p.public(), "token": token}

    def result(self, code: str, secret: str, body: dict[str, Any]) -> Pairing:
        p = self._owned(code, secret)
        ok = body.get("ok")
        message = str(body.get("message", ""))[:MAX_FIELD]
        with self._lock:
            if ok is True:
                p.state, p.message = "done", message or "Connected."
                if body.get("url"):
                    p.url = str(body["url"])[:MAX_FIELD]
            elif ok is False:
                p.state, p.message, p.mode, p.url, p.token = "waiting", message, "", "", ""
            else:
                p.state, p.message = "working", message
            return p


def handle(store: PairingStore, method: str, path: str, headers: Any, body: Any) -> tuple[int, Any]:
    """Route one /connect request. Returns (status, dict for JSON or str for HTML)."""
    path = path.split("?", 1)[0].rstrip("/") or "/connect"
    try:
        if method == "GET" and path == "/connect":
            return 200, PAGE
        if method == "POST" and path == "/connect/new":
            p = store.new()
            return 200, {"code": p.code, "secret": p.secret, "expires_in": TTL}
        parts = path.split("/")  # ["", "connect", "s", code, action?]
        if len(parts) < 4 or parts[2] != "s":
            raise ConnectError(404, "no such page")
        code, action = parts[3], (parts[4] if len(parts) > 4 else "")
        secret = headers.get("X-Connect-Secret", "")
        data = body if isinstance(body, dict) else {}
        if method == "GET" and action == "":
            return 200, store.get(code).public()
        if method == "POST" and action == "choose":
            return 200, store.choose(code, data).public()
        if method == "GET" and action == "poll":
            return 200, store.poll(code, secret)
        if method == "POST" and action == "result":
            return 200, store.result(code, secret, data).public()
        raise ConnectError(404, "no such page")
    except ConnectError as exc:
        return exc.status, {"error": str(exc)}


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>Connect Archive</title>
<style>
  :root {
    --bg: #f4f1ea; --card: #fffdf8; --ink: #1d1b16; --muted: #6b665b; --line: #e3ddd0;
    --accent: #2f5d50; --accent-ink: #fff; --bad: #a33a2b; --good: #2f6d3a;
  }
  @media (prefers-color-scheme: dark) {
    :root { --bg: #15140f; --card: #1e1c16; --ink: #ece7db; --muted: #a39d8f; --line: #333026;
      --accent: #7fb8a4; --accent-ink: #10201b; --bad: #e0806f; --good: #8fcf98; }
  }
  * { box-sizing: border-box; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: var(--bg);
    color: var(--ink); font: 16px/1.5 ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }
  main { width: min(560px, 92vw); padding: 40px 0; }
  .brand { font: 600 13px/1 ui-monospace, "SF Mono", Menlo, monospace; letter-spacing: .14em;
    text-transform: uppercase; color: var(--muted); margin-bottom: 18px; }
  h1 { font: 600 30px/1.15 Georgia, "Iowan Old Style", serif; margin: 0 0 8px; }
  p.lead { color: var(--muted); margin: 0 0 28px; }
  .code { font-family: ui-monospace, Menlo, monospace; background: var(--card); border: 1px solid var(--line);
    padding: 2px 8px; border-radius: 6px; }
  .choices { display: grid; gap: 12px; }
  button.choice { all: unset; cursor: pointer; display: block; background: var(--card);
    border: 1px solid var(--line); border-radius: 12px; padding: 18px 20px; transition: border-color .15s; }
  button.choice:hover, button.choice:focus-visible { border-color: var(--accent); }
  button.choice b { display: block; font-size: 17px; margin-bottom: 2px; }
  button.choice span { color: var(--muted); font-size: 14px; }
  form { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 20px; }
  label { display: block; font-size: 13px; font-weight: 600; margin: 0 0 6px; }
  input { width: 100%; font: 15px ui-monospace, Menlo, monospace; padding: 10px 12px; margin-bottom: 16px;
    color: var(--ink); background: var(--bg); border: 1px solid var(--line); border-radius: 8px; }
  input:focus { outline: 2px solid var(--accent); outline-offset: -1px; }
  .row { display: flex; gap: 10px; align-items: center; }
  .primary { font: 600 15px system-ui, sans-serif; background: var(--accent); color: var(--accent-ink);
    border: 0; border-radius: 8px; padding: 10px 18px; cursor: pointer; }
  .link { all: unset; cursor: pointer; color: var(--muted); font-size: 14px; text-decoration: underline; }
  .status { display: flex; gap: 12px; align-items: flex-start; background: var(--card);
    border: 1px solid var(--line); border-radius: 12px; padding: 18px 20px; }
  .dot { flex: none; width: 10px; height: 10px; border-radius: 50%; margin-top: 8px; background: var(--muted);
    animation: pulse 1.2s infinite ease-in-out; }
  .done .dot { background: var(--good); animation: none; }
  .err { color: var(--bad); font-size: 14px; margin: 0 0 14px; }
  @keyframes pulse { 50% { opacity: .25; } }
  pre { background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px;
    overflow-x: auto; font-size: 13px; }
  .hidden { display: none; }
  footer { margin-top: 28px; color: var(--muted); font-size: 13px; }
</style>
</head>
<body>
<main>
  <div class="brand">Archive</div>

  <section id="nocode" class="hidden">
    <h1>Connect Archive to Claude Code</h1>
    <p class="lead">Archive is shared long-term memory for your agents. Install the plugin, then
      run its connect command. It opens this page with a code.</p>
    <pre>claude plugin marketplace add BL4z3es/Archive
claude plugin install archive@archive</pre>
    <p class="lead">Then, inside Claude Code: <span class="code">/archive:connect</span></p>
  </section>

  <section id="pick" class="hidden">
    <h1>Where should your memory live?</h1>
    <p class="lead">Pairing code <span class="code" id="codeLabel"></span>. Check that Claude Code shows
      the same code.</p>
    <p class="err" id="pickErr"></p>
    <div class="choices">
      <button class="choice" id="goRemote"><b>Connect to a server</b>
        <span>Use an Archive server you already have: paste its URL and token.</span></button>
      <button class="choice" id="goLocal"><b>Install locally</b>
        <span>Run Archive on this computer. Your plugin installs it (a few minutes the first time).</span></button>
    </div>
  </section>

  <section id="remote" class="hidden">
    <h1>Connect to a server</h1>
    <p class="lead">Your plugin checks the URL and token before it saves them.</p>
    <form id="remoteForm" autocomplete="off">
      <p class="err" id="formErr"></p>
      <label for="url">Server URL</label>
      <input id="url" name="url" required spellcheck="false" placeholder="https://example.com/archive/mcp">
      <label for="token">Token</label>
      <input id="token" name="token" type="password" required spellcheck="false" placeholder="paste the bearer token">
      <div class="row"><button class="primary" type="submit">Connect</button>
        <button class="link" type="button" id="back">Back</button></div>
    </form>
  </section>

  <section id="wait" class="hidden">
    <h1 id="waitTitle">Setting up</h1>
    <div class="status" id="statusBox"><div class="dot"></div><div id="statusText">Waiting for your plugin...</div></div>
    <footer id="waitFoot">Keep this page open. Claude Code does the rest.</footer>
  </section>

  <section id="gone" class="hidden">
    <h1>This link has expired</h1>
    <p class="lead" id="goneText">Run <span class="code">/archive:connect</span> in Claude Code again.</p>
  </section>
</main>
<script>
(() => {
  const $ = (id) => document.getElementById(id);
  const base = location.pathname.replace(/\/connect\/?$/, "");
  const code = (new URLSearchParams(location.search).get("code") || "").toUpperCase();
  const api = (p) => base + "/connect/s/" + encodeURIComponent(code) + p;
  const show = (id) => ["nocode", "pick", "remote", "wait", "gone"].forEach(s => $(s).classList.toggle("hidden", s !== id));
  let timer = null;

  async function call(path, body) {
    const r = await fetch(api(path), body === undefined ? {} : {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const data = await r.json().catch(() => ({error: "unexpected reply"}));
    if (!r.ok) throw Object.assign(new Error(data.error || r.statusText), {status: r.status});
    return data;
  }

  function render(s) {
    if (s.state === "waiting") {
      clearInterval(timer); timer = null;
      $("pickErr").textContent = s.message ? s.message : "";
      $("formErr").textContent = s.message ? s.message : "";
      show(s.message && $("url").value ? "remote" : "pick");
      return;
    }
    show("wait");
    const done = s.state === "done";
    $("statusBox").classList.toggle("done", done);
    $("waitTitle").textContent = done ? "Connected" : (s.mode === "local" ? "Installing Archive" : "Connecting");
    $("statusText").textContent = s.message || "Waiting for your plugin...";
    $("waitFoot").textContent = done ? "You can close this tab and go back to Claude Code." :
      "Keep this page open. Claude Code does the rest.";
    if (done) { clearInterval(timer); timer = null; }
  }

  async function refresh() {
    try { render(await call("")); }
    catch (e) { if (e.status === 404) { clearInterval(timer); show("gone"); } }
  }
  function follow() { if (!timer) timer = setInterval(refresh, 1500); }

  async function choose(body) {
    try { render(await call("/choose", body)); follow(); }
    catch (e) { $("formErr").textContent = $("pickErr").textContent = e.message; }
  }

  if (!/^[A-Z2-9]{4}-[A-Z2-9]{4}$/.test(code)) { show("nocode"); return; }
  $("codeLabel").textContent = code;
  $("url").value = location.origin + base + "/mcp";
  $("goRemote").onclick = () => { $("formErr").textContent = ""; show("remote"); $("token").focus(); };
  $("goLocal").onclick = () => choose({mode: "local"});
  $("back").onclick = () => show("pick");
  $("remoteForm").onsubmit = (ev) => {
    ev.preventDefault();
    choose({mode: "remote", url: $("url").value.trim(), token: $("token").value.trim()});
  };
  call("").then((s) => { render(s); if (s.state !== "waiting") follow(); })
    .catch((e) => show(e.status === 404 ? "gone" : "pick"));
})();
</script>
</body>
</html>
"""
