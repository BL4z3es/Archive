"""OpenAI-compatible chat-completions extractor. Owner: T-010.

One adapter, many providers: any server exposing POST `{base_url}/chat/completions`
(OpenAI, OpenRouter, vLLM, llama.cpp server) is addressed the same way, plain
JSON over httpx, no provider SDK (ADR-0008).

Per call: POST with `temperature: 0` and `response_format: {"type":
"json_object"}`, parse `choices[0].message.content` (a ```json fence is
tolerated), validate against `ExtractionResult` with learning dicts
sanitized. Invalid JSON or schema: one retry with the validation error
appended to the user message, then `ValidationFailed`. Timeouts and transport
errors raise `ExtractionFailed` without retry; a 5xx is retried once. Error
messages never contain memory content or the API key.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
from pydantic import ValidationError

from archive.contracts import ExtractionResult, Extractor, Learning
from archive.errors import ValidationFailed

from .dates import start_of_day
from .errors import ExtractionFailed
from .prompt import render_prompt
from .schemas import DEFAULT_PREDICATES, parse_result

_FENCE_START = "```"
MAX_ERRORS = 10
MAX_FUTURE = timedelta(days=365)  # a valid_from further ahead of occurred_at is a model slip
DEFAULT_TIMEZONE = "Europe/Istanbul"  # Settings.timezone default; the pipeline passes the real one
log = logging.getLogger(__name__)


_BARE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def localize_dates(payload: dict[str, Any], timezone: str) -> dict[str, Any]:
    """Turn bare `YYYY-MM-DD` valid_from strings into that day's start in `timezone`.

    `Learning` reads naive datetimes as UTC, which would put an Istanbul date
    three hours early; a date the model wrote means a day in the task's zone.
    """
    learnings = payload.get("learnings")
    if not isinstance(learnings, list):
        return payload
    fixed = []
    for item in learnings:
        raw = item.get("valid_from") if isinstance(item, dict) else None
        if isinstance(raw, str) and _BARE_DATE.match(raw.strip()):
            try:
                day = datetime.strptime(raw.strip(), "%Y-%m-%d")
            except ValueError:
                fixed.append(item)  # impossible date: pydantic rejects it, one retry follows
                continue
            item = {**item, "valid_from": start_of_day(day.date(), timezone).isoformat()}
        fixed.append(item)
    return {**payload, "learnings": fixed}


def check_valid_from(result: ExtractionResult, occurred_at: datetime) -> ExtractionResult:
    """Drop (with a log line) any `valid_from` more than a year after `occurred_at`.

    The pipeline then falls back to `occurred_at`. Logs carry the learning's
    position, never its content.
    """
    ref = occurred_at if occurred_at.tzinfo else occurred_at.replace(tzinfo=UTC)
    learnings: list[Learning] = []
    for index, learning in enumerate(result.learnings):
        if learning.valid_from is not None and learning.valid_from - ref > MAX_FUTURE:
            log.warning(
                "dropping valid_from of learning %d: more than a year after occurred_at", index
            )
            learning = learning.model_copy(update={"valid_from": None})
        learnings.append(learning)
    return result.model_copy(update={"learnings": learnings})


def describe_error(error: Exception) -> str:
    """The validation problems, one per line, without the offending input values."""
    if isinstance(error, ValidationError):
        lines = []
        for item in error.errors(include_input=False, include_url=False)[:MAX_ERRORS]:
            loc = ".".join(str(part) for part in item.get("loc", ())) or "(root)"
            lines.append(f"- {loc}: {item.get('msg', 'invalid')}")
        return "\n".join(lines)
    return f"- {error}"


def strip_json_fence(content: str) -> str:
    """Strip a ```json ... ``` fence, if the model wrapped its answer."""
    text = content.strip()
    if not text.startswith(_FENCE_START):
        return text
    lines = text.splitlines()
    if len(lines) < 2:
        return text
    body = "\n".join(lines[1:])
    if body.rstrip().endswith("```"):
        body = body.rstrip()[:-3]
    return body.strip()


def check_base_url(base_url: str) -> None:
    """H-15: plain http only to a loopback host (local LLM servers); https always."""
    parts = urlsplit(base_url)
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() == "https":
        return
    if parts.scheme.lower() == "http":
        try:
            loopback = host == "localhost" or ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = False
        if loopback:
            return
        raise ValueError(
            f"refusing plain http extractor base URL for host {host!r}: memory text and the "
            "API key would travel unencrypted. Use https, or a loopback host."
        )
    raise ValueError("extractor base URL must start with https:// (or http:// on loopback)")


class OpenAICompatExtractor(Extractor):
    """`Extractor` speaking the OpenAI-compatible `/chat/completions` interface.

    Args:
        base_url: e.g. `https://api.openai.com/v1`; `/chat/completions` is appended.
        model: model name sent in the request body; also `model_id`.
        api_key: sent as `Authorization: Bearer <key>`; None sends no
            Authorization header (local servers).
        timeout: per-request timeout in seconds.
    """

    def __init__(
        self, base_url: str, model: str, api_key: str | None = None, timeout: float = 30.0
    ) -> None:
        check_base_url(base_url)
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.model_id = model
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(timeout))

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def _payload(self, system: str, user: str) -> dict[str, Any]:
        return {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }

    def _user_content(
        self,
        summary: str,
        episodes: list[str],
        occurred_at: datetime | None = None,
        timezone: str = DEFAULT_TIMEZONE,
    ) -> str:
        parts = []
        if occurred_at is not None:
            ref = occurred_at if occurred_at.tzinfo else occurred_at.replace(tzinfo=UTC)
            local = ref.astimezone(ZoneInfo(timezone))
            parts.append(
                f"Occurred at: {local.isoformat(timespec='minutes')} "
                f"({local:%A}, timezone {timezone})\n"
            )
        parts.append(f"Outcome summary:\n{summary}")
        for index, episode in enumerate(episodes, start=1):
            parts.append(f"\nEpisode {index}:\n{episode}")
        return "\n".join(parts)

    async def extract(
        self,
        summary: str,
        episodes: list[str],
        known_entities: list[str],
        *,
        predicates: list[str] | None = None,
        occurred_at: datetime | None = None,
        timezone: str = DEFAULT_TIMEZONE,
    ) -> ExtractionResult:
        """Extract entities and learnings; `predicates` None uses the defaults.

        `occurred_at` and `timezone` go into the prompt so the model resolves
        relative dates against them; a returned `valid_from` more than a year
        after `occurred_at` is dropped (see `check_valid_from`).
        """
        active = predicates if predicates is not None else list(DEFAULT_PREDICATES)
        system = render_prompt(active, known_entities)
        user = self._user_content(summary, episodes, occurred_at, timezone)
        payload = self._payload(system, user)

        def parse(content: str) -> ExtractionResult:
            decoded = self._decode(content)
            if occurred_at is None:
                return parse_result(decoded, self.model_id)
            result = parse_result(localize_dates(decoded, timezone), self.model_id)
            return check_valid_from(result, occurred_at)

        first = await self._post(payload)
        try:
            return parse(first)
        except (ValueError, ValidationError) as exc:
            retry_payload = self._retry_payload(payload, exc)

        second = await self._post(retry_payload)
        try:
            return parse(second)
        except (ValueError, ValidationError) as exc:
            raise ValidationFailed(
                f"extraction output failed schema validation twice ({type(exc).__name__})"
            ) from exc

    def _retry_payload(self, payload: dict[str, Any], error: Exception) -> dict[str, Any]:
        """Copy of `payload` with the validation error appended to the user message."""
        retried = json.loads(json.dumps(payload))  # deep copy
        messages = retried["messages"]
        messages[-1]["content"] += (
            "\n\nYour previous reply was not valid against the required schema:\n"
            f"{describe_error(error)}\n"
            "Return exactly one JSON object that matches the schema; no markdown, no commentary."
        )
        return retried

    def _decode(self, content: str) -> dict[str, Any]:
        """Parse the message content into a JSON object, tolerating a ```json fence."""
        try:
            decoded = json.loads(strip_json_fence(content))
        except json.JSONDecodeError as exc:
            raise ValueError("extraction reply is not valid JSON") from exc
        if not isinstance(decoded, dict):
            raise ValueError("extraction reply is not a JSON object")
        return decoded

    async def _post(self, payload: dict[str, Any]) -> str:
        """POST once, retrying a 5xx once; return `choices[0].message.content`."""
        response = await self._post_once(payload)
        if response.status_code >= 500:
            response = await self._post_once(payload)
        if not 200 <= response.status_code < 300:
            raise ExtractionFailed(f"extraction endpoint returned HTTP {response.status_code}")
        try:
            return response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ExtractionFailed("extraction endpoint reply has an unexpected shape") from exc

    async def _post_once(self, payload: dict[str, Any]) -> httpx.Response:
        try:
            return await self._client.post(
                f"{self.base_url}/chat/completions", json=payload, headers=self._headers()
            )
        except httpx.TimeoutException as exc:
            raise ExtractionFailed("extraction request timed out") from exc
        except httpx.HTTPError as exc:
            raise ExtractionFailed("extraction request failed") from exc

    async def aclose(self) -> None:
        """Release the underlying HTTP connection pool."""
        await self._client.aclose()


__all__ = ["OpenAICompatExtractor", "strip_json_fence"]
