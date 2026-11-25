"""Run AMB's CLI with Archive registered as the `archive` memory provider.

    OMB_ANSWER_LLM=nvidia OMB_ANSWER_MODEL=... OMB_JUDGE_LLM=nvidia OMB_JUDGE_MODEL=... \
    python -m evals.amb.run run --dataset locomo --split locomo10 --memory archive \
        --category conv-41

Same arguments as AMB's `amb` command (see evals/amb/README.md). Additions:
  * memory provider `archive` (evals/amb/provider.py)
  * LLMs `openrouter` and `nvidia`: AMB's OpenAI client pointed at that
    OpenAI-compatible endpoint with temperature 0, matching AMB's GeminiLLM
    (temperature=0.0). Select per role with OMB_ANSWER_LLM / OMB_JUDGE_LLM and
    the model ids in OMB_ANSWER_MODEL / OMB_JUDGE_MODEL. The leaderboard pair
    (google/gemini-3.1-pro-preview answers, google/gemini-2.5-flash-lite judges)
    is reachable through `openrouter`.
  * LLM `claude`: the Claude Agent SDK, authenticated by your `claude login` or
    ANTHROPIC_API_KEY (evals/amb/claude_llm.py), e.g. OMB_ANSWER_MODEL=claude-opus-5-5.
AMB's registry imports every provider eagerly; providers whose packages are not
installed (qdrant, sentence-transformers, mem0) get import stubs so a slim
install loads. Selecting one of those providers then fails, by design.
"""

from __future__ import annotations

import importlib
import os
import sys
import types

_OPTIONAL = {
    "qdrant_client": ("QdrantClient", "models"),
    "sentence_transformers": ("SentenceTransformer",),
    "mem0": ("Memory",),
}


class _Missing:
    def __init__(self, name: str) -> None:
        self._name = name

    def __getattr__(self, attr: str):  # annotations touch attributes at import time
        if attr.startswith("__"):
            raise AttributeError(attr)
        return _Missing(f"{self._name}.{attr}")

    def __call__(self, *a, **kw):
        raise ImportError(f"{self._name} is not installed in this environment")


def stub_optional() -> None:
    """Stub AMB's eagerly imported optional packages that are not installed."""
    for mod, names in _OPTIONAL.items():
        try:
            importlib.import_module(mod)
        except ImportError:
            stub = types.ModuleType(mod)
            for n in names:
                setattr(stub, n, _Missing(f"{mod}.{n}"))
            sys.modules[mod] = stub


ENDPOINTS = {
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "nvidia": ("https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY"),
}


def _compat_llm(name: str):
    from memory_bench.llm.openai import OpenAILLM

    base_url, key_var = ENDPOINTS[name]

    class _Temp0:
        def __init__(self, create) -> None:
            self._create = create

        def create(self, **kw):
            kw.setdefault("temperature", 0.0)
            return self._create(**kw)

    class CompatLLM(OpenAILLM):
        def __init__(self, model: str | None = None) -> None:
            from openai import OpenAI

            if not model:
                raise ValueError(f"{name}: set OMB_ANSWER_MODEL / OMB_JUDGE_MODEL to a model id")

            # a proxy may inject the real key; the client only needs a non-empty one
            self._client = OpenAI(base_url=base_url, api_key=os.environ.get(key_var, "injected"))
            self._client.chat.completions = _Temp0(self._client.chat.completions.create)
            self._model = model

        @property
        def model_id(self) -> str:
            return f"{name}:{self._model}"

    CompatLLM.__name__ = f"{name.capitalize()}LLM"
    return CompatLLM


def main() -> None:
    stub_optional()
    roles = (os.environ.get("OMB_ANSWER_LLM", "groq"), os.environ.get("OMB_JUDGE_LLM", "gemini"))
    if "gemini" not in roles:
        # AMB's `run` insists on a Gemini key even when no Gemini client is created.
        os.environ.setdefault("GEMINI_API_KEY", "unused-no-gemini-llm-selected")
    from memory_bench import llm as amb_llm
    from memory_bench.memory import REGISTRY as MEMORY

    from evals.amb.provider import ArchiveMemoryProvider

    MEMORY["archive"] = ArchiveMemoryProvider
    for name in ENDPOINTS:
        amb_llm.REGISTRY[name] = _compat_llm(name)
    from evals.amb.claude_llm import ClaudeAgentLLM

    amb_llm.REGISTRY["claude"] = ClaudeAgentLLM
    from memory_bench.cli import app

    app(prog_name="python -m evals.amb.run")


if __name__ == "__main__":
    main()
