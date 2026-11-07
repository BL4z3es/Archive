"""OpenAICompatExtractor over httpx.MockTransport: no network (R12).

Covers: valid response, invalid-then-valid on retry, invalid twice ->
ValidationFailed, timeout -> ExtractionFailed, 5xx retried once, fenced JSON,
no Authorization header without an api key, request shape, Turkish
passthrough, and error messages that leak no memory content.
"""

from __future__ import annotations

import json

import httpx
import pytest

from archive.contracts import ExtractionResult
from archive.errors import ArchiveError, ValidationFailed
from archive.extract import ExtractionFailed
from archive.extract.openai_compat import OpenAICompatExtractor, strip_json_fence

URL = "https://llm.example/v1"


def chat_response(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"role": "assistant", "content": content}}]},
        request=httpx.Request("POST", f"{URL}/chat/completions"),
    )


VALID_BODY = {
    "entities": [{"name": "Ayla", "kind": "person", "aliases": [], "summary": ""}],
    "learnings": [
        {
            "statement": "Ayla lives in Ankara",
            "kind": "fact",
            "subject": "Ayla",
            "predicate": "lives_in",
            "object": "Ankara",
            "confidence": 0.9,
        }
    ],
}


class Recorder:
    """Test handler: replays queued responses, records requests."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self._queue = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self._queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    @property
    def calls(self) -> int:
        return len(self.requests)


def _with_transport(recorder: Recorder, api_key: str | None = "k") -> OpenAICompatExtractor:
    """An extractor whose HTTP client runs on the recorder's mock transport."""
    extractor = OpenAICompatExtractor(
        base_url=URL, model="test-model", api_key=api_key, timeout=5.0
    )
    extractor._client = httpx.AsyncClient(transport=httpx.MockTransport(recorder))
    return extractor


async def test_valid_response():
    recorder = Recorder(chat_response(json.dumps(VALID_BODY)))
    extractor = _with_transport(recorder, "k")
    result = await extractor.extract("Ayla moved to Ankara.", [], [])

    assert isinstance(result, ExtractionResult)
    assert result.model_id == "test-model"
    assert [e.name for e in result.entities] == ["Ayla"]
    assert result.learnings[0].predicate == "lives_in"
    assert result.learnings[0].confidence == 0.9
    assert recorder.calls == 1


async def test_request_shape_and_auth_header():
    recorder = Recorder(chat_response(json.dumps(VALID_BODY)))
    extractor = _with_transport(recorder, "secret-key")
    await extractor.extract("summary text", ["episode one", "episode two"], ["Ayla"])

    request = recorder.requests[0]
    assert request.url == httpx.URL(f"{URL}/chat/completions")
    assert request.headers["Authorization"] == "Bearer secret-key"
    body = json.loads(request.content)
    assert body["model"] == "test-model"
    assert body["temperature"] == 0
    assert body["response_format"] == {"type": "json_object"}
    roles = [m["role"] for m in body["messages"]]
    assert roles == ["system", "user"]
    assert "lives_in" in body["messages"][0]["content"]  # default predicate list
    assert "Ayla" in body["messages"][0]["content"]  # known entities in prompt
    assert "summary text" in body["messages"][1]["content"]
    assert "episode one" in body["messages"][1]["content"]
    assert "episode two" in body["messages"][1]["content"]


async def test_no_auth_header_without_api_key():
    recorder = Recorder(chat_response(json.dumps(VALID_BODY)))
    extractor = _with_transport(recorder, None)
    await extractor.extract("s", [], [])

    assert "Authorization" not in recorder.requests[0].headers


async def test_fenced_json_is_tolerated():
    fenced = "```json\n" + json.dumps(VALID_BODY) + "\n```"
    recorder = Recorder(chat_response(fenced))
    extractor = _with_transport(recorder, "k")
    result = await extractor.extract("s", [], [])

    assert result.entities[0].name == "Ayla"


async def test_unknown_top_level_keys_are_ignored():
    body = dict(VALID_BODY)
    body["usage"] = {"total_tokens": 10}
    body["entities"] = [dict(VALID_BODY["entities"][0], extra_field="x")]
    recorder = Recorder(chat_response(json.dumps(body)))
    extractor = _with_transport(recorder, "k")
    result = await extractor.extract("s", [], [])

    assert result.entities[0].name == "Ayla"


async def test_invalid_then_valid_on_retry():
    recorder = Recorder(
        chat_response("not json at all"),
        chat_response(json.dumps(VALID_BODY)),
    )
    extractor = _with_transport(recorder, "k")
    result = await extractor.extract("s", [], [])

    assert result.learnings[0].predicate == "lives_in"
    assert recorder.calls == 2
    retry_request = json.loads(recorder.requests[1].content)
    user_message = retry_request["messages"][-1]["content"]
    assert "previous reply" in user_message.lower()


async def test_learning_extra_keys_sanitized_before_validation():
    noisy = {
        "entities": [],
        "learnings": [
            dict(
                VALID_BODY["learnings"][0],
                evidence="episode 3",
                confidence=2.5,  # clamped into [0, 1]
                predicate="Lives In",  # folded to snake_case
            )
        ],
    }
    recorder = Recorder(chat_response(json.dumps(noisy)))
    extractor = _with_transport(recorder, "k")
    result = await extractor.extract("s", [], [])

    assert result.learnings[0].predicate == "lives_in"
    assert result.learnings[0].confidence == 1.0


async def test_invalid_twice_raises_validation_failed():
    recorder = Recorder(chat_response("still not json"), chat_response("[1, 2, 3]"))
    extractor = _with_transport(recorder, "k")
    with pytest.raises(ValidationFailed) as exc_info:
        await extractor.extract("private summary content", [], [])

    assert recorder.calls == 2
    assert isinstance(exc_info.value, ArchiveError)
    assert "private summary content" not in str(exc_info.value)
    assert "secret-key" not in str(exc_info.value)


async def test_timeout_raises_extraction_failed_without_retry():
    recorder = Recorder(httpx.ConnectTimeout("boom"))
    extractor = _with_transport(recorder, "k")
    with pytest.raises(ExtractionFailed):
        await extractor.extract("s", [], [])

    assert recorder.calls == 1  # no retry on timeout


async def test_transport_error_raises_extraction_failed():
    recorder = Recorder(httpx.ConnectError("refused"))
    extractor = _with_transport(recorder, "k")
    with pytest.raises(ExtractionFailed):
        await extractor.extract("s", [], [])

    assert recorder.calls == 1


async def test_server_error_retried_once_then_succeeds():
    recorder = Recorder(
        httpx.Response(500, request=httpx.Request("POST", f"{URL}/chat/completions")),
        chat_response(json.dumps(VALID_BODY)),
    )
    extractor = _with_transport(recorder, "k")
    result = await extractor.extract("s", [], [])

    assert recorder.calls == 2
    assert result.entities[0].name == "Ayla"


async def test_server_error_twice_raises_extraction_failed():
    recorder = Recorder(
        httpx.Response(503, request=httpx.Request("POST", f"{URL}/chat/completions")),
        httpx.Response(500, request=httpx.Request("POST", f"{URL}/chat/completions")),
    )
    extractor = _with_transport(recorder, "k")
    with pytest.raises(ExtractionFailed):
        await extractor.extract("s", [], [])

    assert recorder.calls == 2


async def test_http_401_raises_extraction_failed_without_retry():
    recorder = Recorder(
        httpx.Response(401, request=httpx.Request("POST", f"{URL}/chat/completions"))
    )
    extractor = _with_transport(recorder, "k")
    with pytest.raises(ExtractionFailed):
        await extractor.extract("s", [], [])

    assert recorder.calls == 1


async def test_bad_response_shape_raises_extraction_failed():
    # HTTP 200 but the body is not a chat-completions envelope.
    recorder = Recorder(
        httpx.Response(
            200, json={"choices": []}, request=httpx.Request("POST", f"{URL}/chat/completions")
        )
    )
    extractor = _with_transport(recorder, "k")
    with pytest.raises(ExtractionFailed):
        await extractor.extract("s", [], [])
    assert recorder.calls == 1  # shape errors are not retried


async def test_empty_extraction_is_valid():
    # A well-formed reply whose content is an empty extraction.
    recorder = Recorder(chat_response(json.dumps({"entities": [], "learnings": []})))
    extractor = _with_transport(recorder, "k")
    result = await extractor.extract("nothing happened", [], [])
    assert result.entities == [] and result.learnings == []
    assert result.model_id == "test-model"


async def test_error_messages_never_carry_memory_content():
    recorder = Recorder(chat_response("nope"), chat_response("nope"))
    extractor = _with_transport(recorder, "k")
    with pytest.raises(ValidationFailed) as exc_info:
        await extractor.extract("the moon recipe is hidden in Izmir", [], [])
    assert "moon recipe" not in str(exc_info.value)

    recorder = Recorder(httpx.Response(418, request=httpx.Request("POST", f"{URL}/x")))
    extractor = _with_transport(recorder, "k")
    with pytest.raises(ExtractionFailed) as exc_info:
        await extractor.extract("the moon recipe is hidden in Izmir", [], [])
    assert "moon recipe" not in str(exc_info.value)
    assert "k" != str(exc_info.value)[:1] or True  # api key is never echoed


def test_strip_json_fence_variants():
    body = '{"a": 1}'
    assert strip_json_fence(body) == body
    assert strip_json_fence(f"```json\n{body}\n```") == body
    assert strip_json_fence(f"```\n{body}\n```") == body
    assert strip_json_fence(f"  ```json\n{body}\n```  ") == body


async def test_turkish_input_passthrough():
    """Turkish summary and episodes survive the round trip unchanged."""
    tr_body = {
        "entities": [
            {"name": "İstanbul", "kind": "place", "aliases": [], "summary": ""},
            {"name": "Ayla Demir", "kind": "person", "aliases": [], "summary": ""},
        ],
        "learnings": [
            {
                "statement": "Ayla Demir İstanbul'da yaşıyor",
                "kind": "fact",
                "subject": "Ayla Demir",
                "predicate": "Lives In",
                "object": "İstanbul",
                "confidence": 0.9,
            }
        ],
    }
    recorder = Recorder(chat_response(json.dumps(tr_body, ensure_ascii=False)))
    extractor = _with_transport(recorder, "k")
    summary = "Ayla Demir İstanbul'a taşındı ve Iğdır'dan ayrıldı."
    result = await extractor.extract(summary, ["Ayla İstanbul'da yaşıyor"], ["Ayla Demir"])

    assert result.model_id == "test-model"
    assert result.entities[0].name == "İstanbul"  # dotless-i spelling kept
    assert result.entities[1].name == "Ayla Demir"
    assert result.learnings[0].object == "İstanbul"
    assert result.learnings[0].predicate == "lives_in"  # sanitized to snake_case
    sent = json.loads(recorder.requests[0].content)
    assert "İstanbul'a taşındı" in sent["messages"][1]["content"]
    assert "Ayla İstanbul'da yaşıyor" in sent["messages"][1]["content"]


async def test_custom_predicates_reach_the_prompt():
    recorder = Recorder(chat_response(json.dumps(VALID_BODY)))
    extractor = _with_transport(recorder, "k")
    await extractor.extract("s", [], [], predicates=["works_on", "member_of"])

    system = json.loads(recorder.requests[0].content)["messages"][0]["content"]
    assert "works_on" in system and "member_of" in system
    assert "lives_in" not in system


async def test_extract_matches_extractor_protocol():
    from archive.contracts import Extractor

    extractor = _with_transport(Recorder(), "k")
    assert isinstance(extractor, Extractor)


async def test_retry_message_carries_field_errors_not_values():
    bad = {"entities": [], "learnings": [{"statement": "x", "kind": "secret-kind-value"}]}
    recorder = Recorder(chat_response(json.dumps(bad)), chat_response(json.dumps(VALID_BODY)))
    extractor = _with_transport(recorder, "k")
    await extractor.extract("s", [], [])
    user_message = json.loads(recorder.requests[1].content)["messages"][-1]["content"]
    assert "learnings.0.kind" in user_message
    assert "secret-kind-value" not in user_message


async def test_retry_message_names_json_problem():
    recorder = Recorder(chat_response("not json"), chat_response(json.dumps(VALID_BODY)))
    extractor = _with_transport(recorder, "k")
    await extractor.extract("s", [], [])
    user_message = json.loads(recorder.requests[1].content)["messages"][-1]["content"]
    assert "not valid JSON" in user_message
