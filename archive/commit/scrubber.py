"""Secret scrubber (RULES R9): runs before anything is stored or sent to an LLM.

`scrub(text) -> (scrubbed, redactions)` replaces each detected secret with
`[REDACTED:<kind>]`. Detectors run in order, most specific first, so a token
is labelled by the most precise detector that sees it.

| Kind | Detects |
|---|---|
| `private_key` | PEM private key blocks |
| `aws_key` | AWS access key ids (AKIA, ASIA, ...) and `aws_secret_access_key = ...` values |
| `api_key` | `sk-`, `glpat-`, Slack `xox?-`, Google `AIza` keys; `api_key: ...` assignments |
| `github_token` | `ghp_`, `gho_`, `ghu_`, `ghs_`, `ghr_`, `github_pat_` tokens |
| `jwt` | three base64url segments starting `eyJ` |
| `bearer_token` | `Bearer <token>` |
| `password` | value after password/pwd/şifre*/parola* and `:`, `=`, is, şu; `scheme://user:PW@` |
| `iban` | IBANs, TR included, validated with mod 97 |
| `card_number` | 13 to 19 digits (spaces or dashes allowed), Luhn-valid |
| `national_id` | Turkish national id (TC Kimlik): 11 digits, checksum-valid |
| `secret` | 32+ char high-entropy mixed tokens; 32+ hex right after key/token/secret |

Ordinary Turkish and English numbers (phone numbers, prices, dates, years,
order numbers that fail the checksums) are left alone. Redaction markers
themselves never match, so scrubbing is idempotent.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass

Validator = Callable[[str], bool]


@dataclass(frozen=True)
class Detector:
    kind: str
    pattern: re.Pattern[str]
    group: int = 0  # which group to redact (0 = the whole match)
    valid: Validator | None = None


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def luhn_ok(s: str) -> bool:
    d = _digits(s)
    if not 13 <= len(d) <= 19 or len(set(d)) == 1:
        return False
    total = 0
    for i, ch in enumerate(reversed(d)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def tckn_ok(s: str) -> bool:
    d = [int(c) for c in _digits(s)]
    if len(d) != 11 or d[0] == 0:
        return False
    odd, even = sum(d[0:9:2]), sum(d[1:8:2])
    return (odd * 7 - even) % 10 == d[9] and sum(d[:10]) % 10 == d[10]


def iban_ok(s: str) -> bool:
    raw = re.sub(r"[\s-]", "", s).upper()
    if not 15 <= len(raw) <= 34 or (raw.startswith("TR") and len(raw) != 26):
        return False
    moved = raw[4:] + raw[:4]
    num = "".join(str(int(c, 36)) for c in moved)
    return int(num) % 97 == 1


def high_entropy(s: str) -> bool:
    if not (re.search(r"[a-z]", s) and re.search(r"[A-Z]", s) and re.search(r"\d", s)):
        return False
    counts = {c: s.count(c) for c in set(s)}
    entropy = -sum(n / len(s) * math.log2(n / len(s)) for n in counts.values())
    return entropy >= 3.5


B = r"(?<![A-Za-z0-9_])"  # not preceded by a token character
E = r"(?![A-Za-z0-9_])"  # not followed by one

DETECTORS: list[Detector] = [
    Detector(
        "private_key",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----", re.S
        ),
    ),
    Detector(
        "aws_key", re.compile(B + r"(?:AKIA|ASIA|AGPA|AIDA|AROA|ANPA|ANVA|AIPA)[A-Z0-9]{16}" + E)
    ),
    Detector(
        "aws_key",
        re.compile(r"(?i)aws_secret_access_key\s*[:=]\s*[\"']?([A-Za-z0-9/+=]{40})"),
        group=1,
    ),
    Detector("api_key", re.compile(B + r"sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}")),
    Detector("api_key", re.compile(B + r"xox[abposr]-[A-Za-z0-9-]{10,}")),
    Detector("api_key", re.compile(B + r"AIza[0-9A-Za-z_-]{35}" + E)),
    Detector(
        "github_token",
        re.compile(B + r"(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})"),
    ),
    Detector("jwt", re.compile(B + r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    Detector("bearer_token", re.compile(r"(?i)\bbearer\s+([A-Za-z0-9._~+/-]{16,}=*)"), group=1),
    Detector(
        "password",
        re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^/\s:@]+:([^@\s/]+)@"),  # URL credentials
        group=1,
    ),
    Detector(
        "password",
        re.compile(
            r"(?i)(?<!\w)(?:password|passwd|pwd|şifre\w*|parola\w*)"
            r"\s*(?:(?:\bis\b|\bşu\b|:|=)\s*)+[\"']?([^\s\"',;:=]+)"
        ),
        group=1,
    ),
    Detector(
        "password",
        re.compile(r"(?i)(?<!\w)(?:şifre\w*|parola\w*)\s+([^\s\"',;]*\d[^\s\"',;]*)"),
        group=1,
    ),  # Turkish without a separator: "parolası 1234abcd" (a value with a digit)
    Detector(
        "api_key",
        re.compile(
            r"(?i)\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|secret[_-]?key|client[_-]?secret)"
            r"\s*[:=]\s*[\"']?([A-Za-z0-9._~+/-]{8,})"
        ),
        group=1,
    ),
    Detector("api_key", re.compile(B + r"glpat-[A-Za-z0-9_-]{20,}")),
    Detector(
        "secret",
        re.compile(r"(?i)\b(?:key|token|secret)\b\W{0,3}([0-9a-f]{32,})" + E),
        group=1,
    ),  # hex secrets after a context word; bare hashes stay (they are not secrets)
    Detector(
        "iban",
        re.compile(
            r"(?i)(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{4}){2,7}(?:[ -]?[A-Z0-9]{1,3})?"
            r"(?![A-Za-z0-9])"
        ),
        valid=iban_ok,
    ),
    Detector("card_number", re.compile(r"(?<![\d-])\d(?:[ -]?\d){12,18}(?![\d-])"), valid=luhn_ok),
    Detector("national_id", re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)"), valid=tckn_ok),
    Detector("secret", re.compile(B + r"[A-Za-z0-9+/_=-]{32,}" + E), valid=high_entropy),
]

MARKER = re.compile(r"\[REDACTED:[a-z_]+\]")


def _valid_prefix(target: str, valid: Validator) -> int | None:
    """Length of the longest prefix of `target`, ending at a group boundary, that is valid.

    A greedy match can swallow a following word or number ("... 1111 2026");
    trying shorter prefixes keeps the checksum detectors from missing it.
    """
    ends = [len(target)] + [i for i in range(len(target) - 1, 0, -1) if target[i] in " -"]
    for end in ends:
        if valid(target[:end].rstrip(" -")):
            return len(target[:end].rstrip(" -"))
    return None


def _apply(det: Detector, text: str) -> tuple[str, int]:
    count = 0

    def repl(m: re.Match[str]) -> str:
        nonlocal count
        whole, offset = m.group(0), m.start(0)
        start, end = m.span(det.group)
        target = whole[start - offset : end - offset]
        if MARKER.fullmatch(target) or m.string.startswith("[REDACTED:", start):
            return whole
        if det.valid is not None:
            cut = _valid_prefix(target, det.valid)
            if cut is None:
                return whole
            end = start + cut
        count += 1
        return whole[: start - offset] + f"[REDACTED:{det.kind}]" + whole[end - offset :]

    return det.pattern.sub(repl, text), count


def scrub(text: str) -> tuple[str, int]:
    """Return (text with secrets replaced by [REDACTED:<kind>], number of redactions)."""
    total = 0
    for det in DETECTORS:
        text, n = _apply(det, text)
        total += n
    return text, total


def scrub_value(value: object) -> tuple[object, int]:
    """Scrub every string inside a JSON-like value (dict, list, str)."""
    if isinstance(value, str):
        return scrub(value)
    if isinstance(value, list):
        out, total = [], 0
        for v in value:
            s, n = scrub_value(v)
            out.append(s)
            total += n
        return out, total
    if isinstance(value, dict):
        res: dict[object, object] = {}
        total = 0
        for k, v in value.items():
            key, m = scrub(k) if isinstance(k, str) else (k, 0)
            s, n = scrub_value(v)
            res[key] = s
            total += n + m
        return res, total
    return value, 0
