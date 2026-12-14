"""Hide common secret formats before text is written to memory (ADR-0018).

Long-term memory never forgets (R4), so a key typed into a logged prompt or a
`memory_remember` call would stay forever. This replaces well-known secret
shapes with `[REDACTED:<kind>]` before anything is written. It is a safety
net, not a guarantee: secrets with no fixed shape (a plain password in a
sentence) are not found.
"""

from __future__ import annotations

import re
from typing import Any

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private-key", re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S
    )),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai-key", re.compile(r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{20,}")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("aws-key-id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("huggingface-token", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b")),
    ("stripe-key", re.compile(r"\b[rs]k_(?:live|test)_[A-Za-z0-9]{20,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}")),
    ("url-credentials", re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)")),
]  # fmt: skip
# "password: x", "API_KEY=x", "token = 'x'": keep the name, hide the value
_ASSIGN = re.compile(
    r"(?i)\b((?:[A-Za-z0-9_]*_)?(?:password|passwd|pwd|secret|token|api[_\-]?key|access[_\-]?key"
    r"|client[_\-]?secret|auth)\b[\"']?\s*[:=]\s*)([\"']?)([^\s\"',;]{6,})\2"
)


def redact(text: str) -> tuple[str, int]:
    """`text` with secrets replaced, and how many were replaced."""
    n = 0
    for kind, pat in _PATTERNS:
        text, k = pat.subn(f"[REDACTED:{kind}]", text)
        n += k

    def assign(m: re.Match[str]) -> str:
        if m.group(3).startswith("[REDACTED:"):
            return m.group(0)
        return f"{m.group(1)}{m.group(2)}[REDACTED:secret]{m.group(2)}"

    text, k = _ASSIGN.subn(assign, text)
    return text, n + k


def redact_value(value: Any) -> tuple[Any, int]:
    """Redact every string inside a JSON-like value (str, list, dict)."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        out, n = [], 0
        for v in value:
            r, k = redact_value(v)
            out.append(r)
            n += k
        return out, n
    if isinstance(value, dict):
        res, n = {}, 0
        for key, v in value.items():
            r, k = redact_value(v)
            res[key] = r
            n += k
        return res, n
    return value, 0
