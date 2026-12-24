"""OAuth 2.1 for the MCP endpoint (T-132, ADR-0021), so Claude Desktop, claude.ai and the
mobile apps can connect: they sign in with OAuth and cannot send the fixed bearer token
that Claude Code and other clients use. That token keeps working beside this.

    GET  /.well-known/oauth-protected-resource[/mcp]  RFC 9728: who signs /mcp's tokens
    GET  /.well-known/oauth-authorization-server      RFC 8414: the endpoints below
    GET  /.well-known/openid-configuration            the same document (some clients ask here)
    POST /oauth/register                              RFC 7591: a client registers itself
    GET  /oauth/authorize                             the consent page
    POST /oauth/authorize                             the owner approves (or not)
    POST /oauth/token                                 a code (PKCE S256) or a refresh token

Ported from claude-tasks (app/oauth.py), stdlib only.

Who may approve: the consent page asks for an Archive token: ARCHIVE_TOKEN or the token of a
client (ADR-0026). The connection then is that client, with its name and rights, and ends when
the client is removed or its token replaced. Wrong answers are throttled per client
address (the last X-Forwarded-For entry) and overall.

Where a client may be sent: registration is open, as MCP clients expect, so the gate is
the redirect URI: Claude's own callback (claude.ai, claude.com), loopback (Claude Code,
mcp-remote) or a `claude*:` app scheme (desktop apps).

Tokens: an access token lasts an hour and a refresh token 30 days; a refresh token is
replaced on every use, and one used twice ends its grant (it was copied). Each is bound
to the endpoint it was issued for, and only its sha256 is stored, in `oauth.json` in
ARCHIVE_HOME (mode 600). Codes live in memory for five minutes.

The address: the issuer is the scheme and host the request came with (X-Forwarded-Proto
from the proxy, then Host) plus X-Forwarded-Prefix (`/archive` behind the shared MCP
name). Plain http only on loopback.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

from archive.service.clients import OWNER, Client, ClientRegistry

log = logging.getLogger("archive.oauth")

ACCESS_TTL = 3600
REFRESH_TTL = 30 * 24 * 3600
CODE_TTL = 300
CLIENTS_MAX = 100
ABANDONED_AFTER = 24 * 3600
BODY_MAX = 64 << 10
SCOPE = "mcp"
AUTH_METHODS = ("none", "client_secret_post", "client_secret_basic")
GRANT_TYPES = ("authorization_code", "refresh_token")
CLAUDE_CALLBACKS = (
    "https://claude.ai/api/mcp/auth_callback",
    "https://claude.com/api/mcp/auth_callback",
)
LOOPBACK = ("localhost", "127.0.0.1", "::1")
APP_SCHEME = re.compile(r"claude[a-z0-9.+-]*")
FAIL_WINDOW = 900
FAILS_PER_ADDRESS = 5
FAILS_TOTAL = 30

HOST = re.compile(r"(?:[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*|\[[0-9A-Fa-f:.]+\])(?::\d{1,5})?")
PREFIX = re.compile(r"(?:/[a-z0-9-]{1,32}){1,4}")
PKCE = re.compile(r"[A-Za-z0-9._~-]{43,128}")
AUTH_PARAMS = ("response_type", "client_id", "redirect_uri", "state", "scope",
               "code_challenge", "code_challenge_method", "resource")  # fmt: skip

PATHS = (
    "/.well-known/oauth-protected-resource",
    "/.well-known/oauth-protected-resource/mcp",
    "/.well-known/oauth-authorization-server",
    "/.well-known/openid-configuration",
    "/oauth/register",
    "/oauth/authorize",
    "/oauth/token",
)

Reply = tuple[int, dict[str, str], bytes]


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _json(status: int, obj: Any, headers: dict[str, str] | None = None) -> Reply:
    h = {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"}
    h.update(headers or {})
    return status, h, json.dumps(obj).encode()


def base_url(headers: Any, local_port: int = 0) -> str | None:
    """https://<host><prefix> the request was made to, or None where OAuth cannot be
    offered (plain http to anything but loopback, or a Host we do not parse)."""
    host = (headers.get("Host") or "").lower()
    proto = headers.get("X-Forwarded-Proto") or "http"
    if not HOST.fullmatch(host) or proto not in ("http", "https"):
        return None
    if proto == "http" and urlsplit(f"//{host}").hostname not in LOOPBACK:
        return None
    prefix = (headers.get("X-Forwarded-Prefix") or "").rstrip("/")
    if prefix and not PREFIX.fullmatch(prefix):
        return None
    return f"{proto}://{host}{prefix}"


def resource_url(headers: Any) -> str | None:
    base = base_url(headers)
    return base and f"{base}/mcp"


def metadata_url(headers: Any) -> str | None:
    base = base_url(headers)
    return base and f"{base}/.well-known/oauth-protected-resource/mcp"


def redirect_allowed(uri: str) -> bool:
    if uri in CLAUDE_CALLBACKS:
        return True
    try:
        p = urlsplit(uri)
    except ValueError:
        return False
    if p.fragment or p.username or p.password:
        return False
    if p.scheme == "http" and p.hostname in LOOPBACK:
        return True
    return bool(APP_SCHEME.fullmatch(p.scheme))


class Store:
    """Clients and token hashes in one JSON file; small, guarded by a lock."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.RLock()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        self.clients: dict[str, dict] = data.get("clients", {})
        self.tokens: dict[str, dict] = data.get("tokens", {})

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"clients": self.clients, "tokens": self.tokens}, fh)
        os.replace(tmp, self.path)

    def prune(self, now: float) -> None:
        self.tokens = {h: t for h, t in self.tokens.items() if t["expires_at"] > now}
        live = {t["client_id"] for t in self.tokens.values()}
        self.clients = {
            c: v for c, v in self.clients.items()
            if c in live or v["created_at"] > now - ABANDONED_AFTER
        }  # fmt: skip


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{title} · Archive</title>
<style>
:root {{ color-scheme: light dark; --bg: #f4f1ea; --card: #fffdf8; --fg: #1d1b16; --muted: #6b665b;
  --line: #e3ddd0; --accent: #2f5d50; --warn: #a33a2b; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg: #15140f; --card: #1e1c16; --fg: #ece7db;
  --muted: #a39d8f; --line: #333026; --accent: #7fb8a4; --warn: #e0806f; }} }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 16px;
  background: var(--bg); color: var(--fg); font: 15px/1.5 system-ui, -apple-system, sans-serif; }}
main {{ width: 100%; max-width: 440px; background: var(--card); border: 1px solid var(--line);
  border-radius: 12px; padding: 24px; }}
.brand {{ font: 600 12px ui-monospace, Menlo, monospace; letter-spacing: .14em; color: var(--muted);
  text-transform: uppercase; margin-bottom: 12px; }}
h1 {{ font: 600 22px/1.2 Georgia, serif; margin: 0 0 12px; }}
p {{ margin: 0 0 12px; }}
.muted {{ color: var(--muted); font-size: 13px; }}
.warn {{ color: var(--warn); }}
code {{ font-size: 13px; word-break: break-all; }}
label {{ display: block; font-weight: 600; margin: 16px 0 6px; }}
input[type=password] {{ width: 100%; padding: 10px 12px; font: 14px ui-monospace, Menlo, monospace;
  color: var(--fg); background: var(--bg); border: 1px solid var(--line); border-radius: 8px; }}
.row {{ display: flex; gap: 8px; margin-top: 16px; }}
button {{ flex: 1; padding: 10px; font: inherit; font-weight: 600; border-radius: 8px; cursor: pointer;
  border: 1px solid var(--line); background: transparent; color: var(--fg); }}
button.go {{ background: var(--accent); border-color: var(--accent); color: var(--card); }}
</style></head><body><main><div class=brand>Archive</div>{body}</main></body></html>"""

PAGE_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
    "frame-ancestors 'none'; base-uri 'none'",
    "Referrer-Policy": "no-referrer",
}


def _page(title: str, body: str, status: int = 200) -> Reply:
    text = PAGE.format(title=html.escape(title), body=body)
    return status, dict(PAGE_HEADERS), text.encode()


def _problem(message: str, status: int = 400) -> Reply:
    return _page("Can't connect", f"<h1>Can't connect</h1><p>{html.escape(message)}</p>"
                 "<p class=muted>Start again from the app you were connecting.</p>", status)  # fmt: skip


def _back(redirect_uri: str, params: dict[str, str]) -> Reply:
    sep = "&" if urlsplit(redirect_uri).query else "?"
    loc = redirect_uri + sep + urlencode(params)
    return 303, {"Location": loc, "Cache-Control": "no-store"}, b""


def _token_error(error: str, description: str, status: int = 400) -> Reply:
    extra = {"WWW-Authenticate": 'Basic realm="archive"'} if status == 401 else {}
    return _json(status, {"error": error, "error_description": description}, extra)


class OAuth:
    def __init__(self, path: Path, clients: ClientRegistry) -> None:
        self.store = Store(path)
        self.clients = clients
        self.codes: dict[str, dict] = {}
        self.fails: list[tuple[float, str]] = []

    # ------------------------------------------------------------ checks
    def _grantee(self, row: dict) -> Client | None:
        """The client a code or token acts as, None once it is removed or has a new token.
        "" is the owner: grants from before ADR-0026 have no key, and a new ARCHIVE_TOKEN
        does not end the owner's connections."""
        key = row.get("client_key", "")
        return self.clients.by_key(key) if key else OWNER

    def client_of(self, token: str, resource: str | None) -> Client | None:
        """The client of a live access token issued for `resource`."""
        if not token or not resource:
            return None
        with self.store.lock:
            row = self.store.tokens.get(_sha(token))
        if (not row or row["kind"] != "access" or row["expires_at"] <= time.time()
                or not hmac.compare_digest(row["resource"], resource)):  # fmt: skip
            return None
        return self._grantee(row)

    # ------------------------------------------------------------ routing
    def handle(self, method: str, path: str, headers: Any, body: bytes) -> Reply | None:
        """A reply for an OAuth path, or None for any other path."""
        route = path.split("?", 1)[0].rstrip("/") or "/"
        if route not in PATHS:
            return None
        base = base_url(headers)
        if not base:
            return _json(404, {"error": "not found"})
        if len(body) > BODY_MAX:
            return _json(413, {"error": "too large"})
        query = dict(parse_qsl(urlsplit(path).query))
        if method == "GET" and route.startswith("/.well-known/oauth-protected-resource"):
            return _json(200, {
                "resource": f"{base}/mcp",
                "authorization_servers": [base],
                "bearer_methods_supported": ["header"],
                "scopes_supported": [SCOPE],
                "resource_name": "Archive",
            })  # fmt: skip
        if method == "GET" and route in ("/.well-known/oauth-authorization-server",
                                         "/.well-known/openid-configuration"):  # fmt: skip
            return _json(200, {
                "issuer": base,
                "authorization_endpoint": f"{base}/oauth/authorize",
                "token_endpoint": f"{base}/oauth/token",
                "registration_endpoint": f"{base}/oauth/register",
                "response_types_supported": ["code"],
                "grant_types_supported": list(GRANT_TYPES),
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": list(AUTH_METHODS),
                "scopes_supported": [SCOPE],
                "authorization_response_iss_parameter_supported": True,
            })  # fmt: skip
        if method == "POST" and route == "/oauth/register":
            return self.register(body)
        if route == "/oauth/authorize" and method == "GET":
            client, redirect_uri, problem = self._check(headers, query)
            return problem or self._consent(headers, client, redirect_uri, query)
        if route == "/oauth/authorize" and method == "POST":
            return self.authorize(headers, body)
        if route == "/oauth/token" and method == "POST":
            return self.token(headers, body)
        return _json(405, {"error": "method not allowed"})

    # -------------------------------------------------------- registration
    def register(self, body: bytes) -> Reply:
        def err(error: str, description: str) -> Reply:
            return _json(400, {"error": error, "error_description": description})

        try:
            meta = json.loads(body or b"null")
        except ValueError:
            meta = None
        if not isinstance(meta, dict):
            return err("invalid_client_metadata", "The body must be a JSON object.")
        uris = meta.get("redirect_uris")
        if (not isinstance(uris, list) or not uris or len(uris) > 10
                or not all(isinstance(u, str) for u in uris)):  # fmt: skip
            return err("invalid_redirect_uri", "redirect_uris must list one to ten URIs.")
        bad = [u for u in uris if not redirect_allowed(u)]
        if bad:
            return err("invalid_redirect_uri",
                       f"Only Claude's callback, loopback or a claude app scheme, not {bad[0]}.")  # fmt: skip
        auth = meta.get("token_endpoint_auth_method", "client_secret_basic")
        if auth not in AUTH_METHODS:
            return err("invalid_client_metadata", f"token_endpoint_auth_method: {AUTH_METHODS}")
        grants = meta.get("grant_types", ["authorization_code"])
        if not isinstance(grants, list) or not set(grants) <= set(GRANT_TYPES):
            return err("invalid_client_metadata", f"grant_types may only hold {GRANT_TYPES}.")
        if meta.get("response_types", ["code"]) != ["code"]:
            return err("invalid_client_metadata", 'response_types must be ["code"].')
        name = meta.get("client_name")
        name = name.strip()[:100] if isinstance(name, str) and name.strip() else None
        now = time.time()
        with self.store.lock:
            self.store.prune(now)
            if len(self.store.clients) >= CLIENTS_MAX:
                return err("invalid_client_metadata", "Too many registered clients.")
            client_id = "ar-" + secrets.token_urlsafe(16)
            secret = secrets.token_urlsafe(32) if auth != "none" else None
            self.store.clients[client_id] = {
                "name": name, "redirect_uris": uris,
                "secret_hash": secret and _sha(secret), "created_at": now,
            }  # fmt: skip
            self.store.save()
        log.info("oauth: registered client %s (%s)", client_id, name or "no name")
        out: dict[str, Any] = {
            "client_id": client_id, "client_id_issued_at": int(now), "redirect_uris": uris,
            "grant_types": grants, "response_types": ["code"], "token_endpoint_auth_method": auth,
        }  # fmt: skip
        if name:
            out["client_name"] = name
        if secret:
            out.update(client_secret=secret, client_secret_expires_at=0)
        return _json(201, out)

    # ----------------------------------------------------------- authorize
    def _check(self, headers: Any, q: dict[str, str]) -> tuple[dict | None, str, Reply | None]:
        client = self.store.clients.get(q.get("client_id", ""))
        if not client:
            return (
                None,
                "",
                _problem("This app isn't registered here, or its registration expired."),
            )
        uris = client["redirect_uris"]
        redirect_uri = q.get("redirect_uri") or (uris[0] if len(uris) == 1 else "")
        if redirect_uri not in uris:
            return None, "", _problem("The app asked to be sent somewhere it didn't register.")

        def fail(error: str, description: str) -> tuple[None, str, Reply]:
            out = {"error": error, "error_description": description, "iss": base_url(headers) or ""}
            if q.get("state"):
                out["state"] = q["state"]
            return None, "", _back(redirect_uri, out)

        if q.get("response_type") != "code":
            return fail("unsupported_response_type", "Only response_type=code is supported.")
        if q.get("code_challenge_method") != "S256" or not PKCE.fullmatch(
            q.get("code_challenge", "")
        ):
            return fail("invalid_request", "PKCE with code_challenge_method=S256 is required.")
        resource = q.get("resource")
        if resource and resource.rstrip("/") != resource_url(headers):
            return fail(
                "invalid_target", f"This server issues tokens for {resource_url(headers)} only."
            )
        return client, redirect_uri, None

    def _consent(self, headers: Any, client: dict | None, redirect_uri: str, q: dict[str, str],
                 error: str | None = None, status: int = 200) -> Reply:  # fmt: skip
        name = html.escape((client or {}).get("name") or "An app")
        dest = urlsplit(redirect_uri)
        where = ("Claude" if redirect_uri in CLAUDE_CALLBACKS else
                 "a program on this device")  # fmt: skip
        hidden = "".join(f'<input type=hidden name="{k}" value="{html.escape(q[k])}">'
                         for k in AUTH_PARAMS if q.get(k))  # fmt: skip
        body = (
            f"<h1>Connect {name} to Archive?</h1>"
            "<p>It will be able to do what the token you enter allows: with the main Archive "
            "token, read and write all of your memory.</p>"
            f"<p class=muted>You will be sent back to {where}: <code>"
            f"{html.escape(dest.scheme)}://{html.escape(dest.netloc)}</code>. "
            "Approve only if you just asked to connect.</p>"
            + (f"<p class=warn>{html.escape(error)}</p>" if error else "")
            + f"<form method=post action={html.escape(base_url(headers) or '')}/oauth/authorize>"
            + hidden
            + "<label for=tok>Archive token</label>"
            "<input id=tok type=password name=password autocomplete=current-password autofocus>"
            "<div class=row><button type=submit name=decision value=deny>Deny</button>"
            "<button class=go type=submit name=decision value=approve>Approve</button></div></form>"
        )
        return _page("Connect", body, status)

    def _throttled(self, address: str, now: float) -> bool:
        self.fails[:] = [f for f in self.fails if f[0] > now - FAIL_WINDOW]
        mine = sum(1 for f in self.fails if f[1] == address)
        return len(self.fails) >= FAILS_TOTAL or mine >= FAILS_PER_ADDRESS

    def authorize(self, headers: Any, body: bytes) -> Reply:
        form = dict(parse_qsl(body.decode("utf-8", "replace")))
        q = {k: form[k] for k in AUTH_PARAMS if k in form}
        client, redirect_uri, problem = self._check(headers, q)
        if problem:
            return problem
        back = {"iss": base_url(headers) or "", **({"state": q["state"]} if q.get("state") else {})}
        if form.get("decision") != "approve":
            return _back(redirect_uri, {"error": "access_denied",
                                        "error_description": "The owner said no.", **back})  # fmt: skip
        now = time.time()
        address = (headers.get("X-Forwarded-For") or "").split(",")[-1].strip() or "local"
        if self._throttled(address, now):
            return self._consent(headers, client, redirect_uri, q,
                                 "Too many wrong attempts. Try again in 15 minutes.", 429)  # fmt: skip
        answer = form.get("password", "").strip()
        grantee = self.clients.by_token(answer)
        if grantee is None:
            self.fails.append((now, address))
            log.warning("oauth: wrong token on the consent page from %s", address)
            time.sleep(1.0)
            return self._consent(headers, client, redirect_uri, q,
                                 "That isn't an Archive token.", 401)  # fmt: skip
        for k in [k for k, v in self.codes.items() if v["expires_at"] < now]:
            del self.codes[k]
        code = secrets.token_urlsafe(32)
        client_id = q["client_id"]
        self.codes[_sha(code)] = {
            "client_id": client_id, "redirect_uri": redirect_uri,
            "redirect_given": bool(q.get("redirect_uri")), "challenge": q["code_challenge"],
            "resource": resource_url(headers), "expires_at": now + CODE_TTL,
            "client_key": grantee.key,
        }  # fmt: skip
        log.info("oauth: approved %s as %s from %s", client_id, grantee.name, address)
        return _back(redirect_uri, {"code": code, **back})

    # --------------------------------------------------------------- token
    def _client_auth(self, headers: Any, form: dict[str, str]) -> tuple[str, dict] | None:
        client_id, secret = form.get("client_id"), form.get("client_secret")
        auth = headers.get("Authorization") or ""
        if auth.lower().startswith("basic "):
            try:
                user, _, password = base64.b64decode(auth[6:]).decode().partition(":")
            except ValueError:
                return None
            client_id, secret = unquote(user), unquote(password)
        client = self.store.clients.get(client_id or "")
        if not client:
            return None
        if client["secret_hash"] and not (
            secret and hmac.compare_digest(_sha(secret), client["secret_hash"])
        ):
            return None
        return str(client_id), client

    def _issue(
        self, client_id: str, grant_id: str, resource: str, client_key: str, now: float
    ) -> Reply:
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        base = {"grant_id": grant_id, "client_id": client_id, "resource": resource,
                "created_at": now, "used_at": None, "client_key": client_key}  # fmt: skip
        self.store.tokens[_sha(access)] = {**base, "kind": "access", "expires_at": now + ACCESS_TTL}
        self.store.tokens[_sha(refresh)] = {**base, "kind": "refresh",
                                            "expires_at": now + REFRESH_TTL}  # fmt: skip
        self.store.save()
        return _json(200, {"access_token": access, "token_type": "Bearer",
                           "expires_in": ACCESS_TTL, "refresh_token": refresh, "scope": SCOPE},
                     {"Pragma": "no-cache"})  # fmt: skip

    def token(self, headers: Any, body: bytes) -> Reply:
        form = dict(parse_qsl(body.decode("utf-8", "replace")))
        now = time.time()
        with self.store.lock:
            found = self._client_auth(headers, form)
            if not found:
                return _token_error("invalid_client", "Unknown client, or the wrong secret.", 401)
            client_id, _ = found
            here = resource_url(headers)
            resource = form.get("resource")
            if resource and resource.rstrip("/") != here:
                return _token_error("invalid_target", f"This server issues tokens for {here} only.")
            self.store.prune(now)
            grant = form.get("grant_type")
            if grant == "authorization_code":
                code = self.codes.pop(_sha(form.get("code", "")), None)  # single use
                if not code or code["expires_at"] < now or code["client_id"] != client_id:
                    return _token_error("invalid_grant", "The code is unknown, used or expired.")
                if code["redirect_given"] and form.get("redirect_uri") != code["redirect_uri"]:
                    return _token_error("invalid_grant", "redirect_uri does not match.")
                verifier = form.get("code_verifier", "")
                digest = hashlib.sha256(verifier.encode()).digest()
                challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
                if not PKCE.fullmatch(verifier) or not hmac.compare_digest(
                    challenge, code["challenge"]
                ):
                    return _token_error("invalid_grant", "code_verifier does not match.")
                if code["resource"] != here:
                    return _token_error("invalid_grant", "The code was issued for another address.")
                if self._grantee(code) is None:
                    return _token_error("invalid_grant", "The Archive client was removed.")
                log.info("oauth: tokens for %s", client_id)
                return self._issue(client_id, secrets.token_urlsafe(16), code["resource"],
                                   code["client_key"], now)  # fmt: skip
            if grant == "refresh_token":
                h = _sha(form.get("refresh_token", ""))
                row = self.store.tokens.get(h)
                if not row or row["kind"] != "refresh" or row["client_id"] != client_id:
                    return _token_error("invalid_grant", "Unknown refresh token.")
                if row["resource"] != here:
                    return _token_error(
                        "invalid_grant", "The refresh token is for another address."
                    )
                if row["used_at"] is not None:
                    gid = row["grant_id"]
                    self.store.tokens = {k: t for k, t in self.store.tokens.items()
                                         if t["grant_id"] != gid}  # fmt: skip
                    self.store.save()
                    log.warning("oauth: refresh token of %s used twice; grant ended", client_id)
                    return _token_error("invalid_grant", "The refresh token was already used.")
                if self._grantee(row) is None:
                    return _token_error("invalid_grant", "The Archive client was removed.")
                row["used_at"] = now
                return self._issue(client_id, row["grant_id"], row["resource"],
                                   row.get("client_key", ""), now)  # fmt: skip
            return _token_error("unsupported_grant_type",
                                "grant_type must be authorization_code or refresh_token.")  # fmt: skip
