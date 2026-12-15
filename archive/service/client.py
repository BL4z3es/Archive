"""Client of the Archive daemon (ADR-0018). Stdlib only: hooks use it and must start fast.

from archive.service.client import ArchiveClient
mem = ArchiveClient().session("my-agent")       # starts the daemon if needed
mem.call("task_start", title="Fix the flaky CI test", steps=["Reproduce", "Patch"])
mem.call("memory_remember", label="CI runner", text="GitHub Actions, ubuntu-24.04")
print(mem.call("ltm_search", query="CI"))

With `ARCHIVE_URL` (and `ARCHIVE_TOKEN`) set, the client uses that hosted daemon:
it never starts, restarts or stops one.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

from archive.service.config import Settings, build_id

# Never send local daemon traffic through HTTP(S)_PROXY.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
# A hosted daemon (ARCHIVE_URL) is a normal remote service: proxies apply.
_REMOTE_OPENER = urllib.request.build_opener()


class DaemonUnavailable(RuntimeError):
    pass


class ArchiveClient:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        autostart: bool = True,
        start_timeout: float = 300.0,
        timeout: float = 300.0,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.autostart = autostart and not self.settings.remote
        self.start_timeout = start_timeout
        self.timeout = timeout
        self._checked_build = False

    # ------------------------------------------------------------ transport
    def _info(self) -> dict[str, Any] | None:
        try:
            return json.loads(self.settings.info_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _request(
        self, method: str, path: str, body: dict | None = None, timeout: float | None = None
    ) -> dict[str, Any]:
        if self.settings.remote:
            base, token, opener = self.settings.url, self.settings.token, _REMOTE_OPENER
        else:
            info = self._info()
            if not info:
                raise DaemonUnavailable(f"no daemon ({self.settings.info_path} missing)")
            base, token = f"http://127.0.0.1:{int(info['port'])}", info["token"]
            opener = _OPENER
        req = urllib.request.Request(
            f"{base}{path}",
            data=None if body is None else json.dumps(body).encode("utf-8"),
            method=method,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with opener.open(req, timeout=timeout or self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            raise DaemonUnavailable(f"HTTP {exc.code}: {detail}") from exc
        except (OSError, ValueError) as exc:
            raise DaemonUnavailable(str(exc)) from exc

    # ------------------------------------------------------------- lifecycle
    def health(self, timeout: float = 2.0) -> dict[str, Any] | None:
        try:
            return self._request("GET", "/v1/health", timeout=timeout)
        except DaemonUnavailable:
            return None

    def spawn(self) -> None:
        """Start a daemon in the background (a second one exits at once: OS lock)."""
        self.settings.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        env = {**os.environ, "ARCHIVE_HOME": str(self.settings.home)}
        logf = open(self.settings.log_path, "ab")  # noqa: SIM115 (handed to the child)
        kwargs: dict[str, Any] = {}
        if os.name == "nt":
            flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED, NEW_GROUP, NO_WINDOW
            kwargs["creationflags"] = flags
        else:
            kwargs["start_new_session"] = True
        try:
            subprocess.Popen(
                [sys.executable, "-m", "archive", "daemon", "run"],
                stdin=subprocess.DEVNULL,
                stdout=logf,
                stderr=subprocess.STDOUT,
                env=env,
                close_fds=True,
                **kwargs,
            )
        finally:
            logf.close()

    def ensure(self, *, wait: bool = True, ready: bool = True) -> dict[str, Any] | None:
        """Health of a running daemon, starting one if allowed.

        wait=False returns at once (None if it had to be started). ready=True also
        waits for the embedder to load."""
        h = self.health()
        if h is not None and self._stale(h):
            h = None  # restarted below
        if h is not None and (h.get("ready") or not ready or h.get("error")):
            return h
        if h is None:
            if not self.autostart:
                raise DaemonUnavailable("daemon not running (autostart off)")
            self.spawn()
        if not wait:
            return None
        deadline = time.monotonic() + self.start_timeout
        while time.monotonic() < deadline:
            h = self.health()
            if h is not None and (h.get("ready") or not ready or h.get("error")):
                return h
            time.sleep(0.2)
        raise DaemonUnavailable(f"daemon did not start in {self.start_timeout:.0f}s")

    def _stale(self, h: dict[str, Any]) -> bool:
        """True (after stopping it) if the daemon runs older sources than this client."""
        if self._checked_build or not self.autostart or self.settings.remote:
            return False
        self._checked_build = True
        if int(h.get("build") or 0) >= build_id():
            return False
        self.shutdown()
        deadline = time.monotonic() + 10
        while self.health(timeout=0.5) is not None and time.monotonic() < deadline:
            time.sleep(0.1)
        return True

    # ------------------------------------------------------------------- API
    def tools(self) -> list[dict]:
        self.ensure(ready=False)
        return self._request("GET", "/v1/tools")["tools"]

    def call(self, session: str, tool: str, args: dict | None = None) -> str:
        self.ensure(ready=False)  # calls queue behind the model load
        body = {"session": session, "tool": tool, "args": args or {}}
        return str(self._request("POST", "/v1/call", body)["text"])

    def event(
        self, session: str, name: str, payload: dict | None = None, timeout: float | None = None
    ) -> str:
        body = {**(payload or {}), "session": session}
        return str(self._request("POST", f"/v1/hook/{name}", body, timeout=timeout)["context"])

    def shutdown(self) -> bool:
        if self.settings.remote:
            return False  # a hosted daemon is stopped where it runs, not by its clients
        try:
            self._request("POST", "/v1/shutdown", {}, timeout=5.0)
            return True
        except DaemonUnavailable:
            return False

    def session(self, key: str) -> ClientSession:
        return ClientSession(self, key)


class ClientSession:
    """One agent session: its own task and Limbo over the shared long-term graph."""

    def __init__(self, client: ArchiveClient, key: str) -> None:
        self.client = client
        self.key = key

    def call(self, tool: str, **args: Any) -> str:
        return self.client.call(self.key, tool, args)

    def tools(self) -> list[dict]:
        """Tool specs (OpenAI function-calling JSON) to hand to a model."""
        return self.client.tools()
