"""AMB LLM backed by the Claude Agent SDK (`claude-agent-sdk`).

The SDK drives the Claude Code CLI, which authenticates the way the CLI does:
your `claude login` (Claude subscription) or `ANTHROPIC_API_KEY`. No key is
read here. Select it per role in evals/amb/run.py:

    OMB_ANSWER_LLM=claude OMB_ANSWER_MODEL=claude-opus-5-5

Each `generate` call is one isolated single-turn query: no built-in tools, no
filesystem settings, no CLAUDE.md (empty temp cwd), a short system prompt
instead of Claude Code's, and the JSON schema enforced through the SDK's
structured output. Settings:

| Variable | Default | Meaning |
|---|---|---|
| `OMB_CLAUDE_EFFORT` | `medium` | effort level (Claude Opus 5.5's API default) |
| `OMB_CLAUDE_LOG` | unset | append one JSON line per call (model, ms, cost, usage) |
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import time

from memory_bench.llm.base import LLM, Schema

_SYSTEM = (
    "You answer questions about a user's past conversations using only the context "
    "in the prompt. Return the requested JSON object and nothing else."
)
_MAX_RETRIES = 6
_RETRY_BASE_DELAY = 10.0
_CWD = tempfile.mkdtemp(prefix="amb-claude-")


class ClaudeAgentLLM(LLM):
    def __init__(self, model: str | None = None) -> None:
        if not model:
            raise ValueError("claude: set OMB_ANSWER_MODEL / OMB_JUDGE_MODEL, e.g. claude-opus-5-5")
        self._model = model
        self._effort = os.environ.get("OMB_CLAUDE_EFFORT", "medium")
        self._log = os.environ.get("OMB_CLAUDE_LOG")

    @property
    def model_id(self) -> str:
        return f"claude:{self._model}@{self._effort}"

    async def _query(self, prompt: str, schema: Schema) -> tuple[dict, dict]:
        from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

        options = ClaudeAgentOptions(
            model=self._model,
            system_prompt=_SYSTEM,
            tools=[],
            setting_sources=[],
            cwd=_CWD,
            max_turns=3,  # structured output may take a tool turn
            effort=self._effort,
            output_format={
                "type": "json_schema",
                "schema": {
                    "type": "object",
                    "properties": schema.properties,
                    "required": schema.required,
                    "additionalProperties": False,
                },
            },
        )
        result = None
        async for msg in query(prompt=prompt, options=options):
            if isinstance(msg, ResultMessage):
                result = msg
        if result is None:
            raise RuntimeError("claude: no result message")
        if result.is_error:
            status = f"{result.subtype} {result.api_error_status} {result.errors}"
            raise RuntimeError(f"claude: {status}")
        data = result.structured_output
        if data is None and result.result:
            data = json.loads(result.result)
        if not isinstance(data, dict) or any(k not in data for k in schema.required):
            raise ValueError(f"claude: reply does not match schema: {str(data)[:200]}")
        stats = {
            "ms": result.duration_ms,
            "cost_usd": result.total_cost_usd,
            "usage": result.usage,
            "turns": result.num_turns,
        }
        return data, stats

    def generate(self, prompt: str, schema: Schema) -> dict:
        delay = _RETRY_BASE_DELAY
        last: Exception | None = None
        for attempt in range(_MAX_RETRIES):
            try:
                data, stats = asyncio.run(self._query(prompt, schema))
                if self._log:
                    with open(self._log, "a", encoding="utf-8") as f:
                        row = {"model": self._model, "effort": self._effort, **stats}
                        f.write(json.dumps(row) + "\n")
                return data
            except Exception as e:  # CLI exits, rate limits, overload, malformed replies
                last = e
                if attempt < _MAX_RETRIES - 1:
                    time.sleep(delay)
                    delay = min(delay * 2, 300.0)
        raise RuntimeError(f"claude: failed after {_MAX_RETRIES} attempts: {last}")
