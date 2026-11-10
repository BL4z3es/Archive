"""Secret scrubber (RULES R9): runs before anything is stored or sent to an LLM.

`scrub(text) -> (scrubbed, redactions)` replaces each detected secret with
`[REDACTED:<kind>]`. Every detector runs over the original text and reports
spans; overlapping spans are merged (the most specific detector, the earliest
in `DETECTORS`, names the kind), so a secret is never missed because another
detector redacted a neighbouring word first.

| Kind | Detects |
|---|---|
| `private_key` | PEM / PGP private key blocks; a BEGIN line without END redacts the next 16 KB |
| `aws_key` | AWS access key ids (AKIA, ASIA, ...) and `aws_secret_access_key = ...` values |
| `api_key` | `sk-`, `glpat-`, Slack `xox?-`, Google `AIza` / `ya29.`; `api_key: ...` assignments |
| `github_token` | `ghp_`, `gho_`, `ghu_`, `ghs_`, `ghr_`, `github_pat_` tokens |
| `jwt` | three base64url segments starting `eyJ` |
| `webhook` | Slack and Discord webhook URLs |
| `basic_auth` | `Authorization: Basic <b64>`; bare `Basic <b64>` that decodes to `user:pw` |
| `bearer_token` | `Bearer <token>` |
| `otp` | digits after OTP, one-time password, verification / SMS code, doğrulama / onay kodu |
| `pin` | 4 to 8 digits after PIN (pin kodu, pin code, PIN'im ...) |
| `cvv` | 3 or 4 digits after CVV / CVC / güvenlik kodu / security code |
| `password` | value after password/pwd/passphrase/şifre*/parola* and `:` `=` `-` is şu; |
| | a phrase after `password:` (8 words); `pass: value`; `scheme://user:PW@` |
| `secret` | credential-like value after `secret:` / `token:`; 32+ char high-entropy tokens; |
| | 32+ hex after key/token/secret |
| `passport` | passport number after pasaport / passport |
| `iban` | IBANs, TR included, validated with mod 97 |
| `card_number` | 13 to 19 digits (spaces, dots or dashes allowed), Luhn-valid |
| `national_id` | TC Kimlik: 11 digits (spaces, dots or dashes allowed), checksum-valid |

Ordinary Turkish and English numbers (phone numbers, prices, dates, years,
order numbers that fail the checksums) are left alone, and so are the words
"pin", "pass" and "token" in other senses: a keyword only counts when a value
that fits it follows. Redaction markers themselves never match, so scrubbing
is idempotent.

Time and size (H-1). Every pattern is linear in the text: quantifiers over
overlapping classes are possessive or bounded, patterns that could rescan one
long run from every start position are anchored on a literal or on the start of
the run, and checksum validators only ever see bounded matches (cards, ids) or
one whole token (entropy). `re` holds the GIL for the length of one call, so
the text is also cut into windows of at most `MAX_SCRUB_CHARS` characters
(overlapping by `SCRUB_OVERLAP_CHARS`, so a secret straddling a cut lies whole
inside one window); a longer text is never skipped, only scrubbed window by
window, and the spans of all windows are merged. Async callers run `scrub` with
`asyncio.to_thread`. Known limit: a private key longer than the overlap that
straddles a cut is redacted up to the cut and from the next window's start only
if its lines look like secrets on their own.
"""

from __future__ import annotations

import base64
import binascii
import math
import re
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace

from archive import policy

# The window is the policy key `limits.scrub_window_chars` once the store has loaded a row for
# it (ADR-0011); this constant is the fallback when it has not (pure unit tests, no database).
MAX_SCRUB_CHARS = 65_536  # longest text one scrub pass sees; longer text is scrubbed in windows
SCRUB_OVERLAP_CHARS = 16_384  # windows overlap by this much (more than any secret but a huge key)

Validator = Callable[[str], bool]
Extender = Callable[[str, "re.Match[str]", int], int]
Span = tuple[int, int, int, str]  # start, end, detector order, kind


@dataclass(frozen=True)
class Detector:
    kind: str
    pattern: re.Pattern[str]
    group: int | str = 0  # which group to redact (0 = the whole match)
    valid: Validator | None = None
    trim: bool = False  # on a failed check, try shorter prefixes (bounded targets only)
    extend: Extender | None = None  # may lengthen the span past the group (bounded)
    needles: tuple[str, ...] = ()  # skip the detector unless one occurs in the folded text
    min_len: int = 0  # shortest valid match when `trim` is on


_NON_DIGIT = re.compile(r"\D")


def _digits(s: str) -> str:
    return _NON_DIGIT.sub("", s)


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


_LOWER, _UPPER, _DIGIT = re.compile(r"[a-z]"), re.compile(r"[A-Z]"), re.compile(r"\d")


def high_entropy(s: str) -> bool:
    if not (_LOWER.search(s) and _UPPER.search(s) and _DIGIT.search(s)):
        return False
    n = len(s)
    entropy = -sum(c / n * math.log2(c / n) for c in Counter(s).values())
    return entropy >= 3.5


def credential_like(s: str) -> bool:
    """A value that plausibly is a credential: 6+ chars with a digit or a symbol."""
    return len(s) >= 6 and any(c.isdigit() or c in "!@#$%^&*_+~?/\\|<>" for c in s)


def basic_userpass(s: str) -> bool:
    """True if `s` is base64 of printable text containing `user:password`."""
    raw = s.rstrip("=")
    try:
        text = base64.b64decode(raw + "=" * (-len(raw) % 4), validate=True).decode("utf-8")
    except (binascii.Error, ValueError):
        return False
    return ":" in text and text.isprintable()


B = r"(?<![A-Za-z0-9_])"  # not preceded by a token character
E = r"(?![A-Za-z0-9_])"  # not followed by one

# Separator between a context word and its value: any of is / şu / : / = / -> / => / " - ",
# at most three in a row ("password is: x"), whitespace bounded. Linear: every repetition
# consumes a non-space token, so the whitespace runs cannot split two ways.
_SEP_TOKEN = r"(?:\bis\b|\bşu\b|\bşudur\b|->|=>|:|=|[-–—](?=\s))"
SEP = rf"\s{{0,8}}(?:{_SEP_TOKEN}\s{{0,8}}){{0,3}}"  # zero or more
SEP1 = rf"\s{{0,8}}(?:{_SEP_TOKEN}\s{{0,8}}){{1,3}}"  # at least one
_Q = r"[\"']?"  # an optional quote (JSON keys and values)
_PUNCT_SEP = re.compile(r"[:=>\-–—]")

_ALPHA_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
_PHRASE_WORD = re.compile(r"[ ]+(?![^\s\"',;:=]{0,64}[:=])([^\s\"',;:=.!?\[\]]{1,64}+)")
_MAX_PHRASE_WORDS = 7  # after the first word: "password: correct horse battery staple"


def _extend_phrase(text: str, m: re.Match[str], end: int) -> int:
    """`password: correct horse battery staple`: a plain word after `:`/`=`/`-` starts a phrase.

    Only with an explicit separator ("password is required" stays one word) and only while the
    next word is not itself a `label:`; at most 8 words, never across a line or a sentence end.
    """
    first = text[m.start("val") : end]
    if not _PUNCT_SEP.search(m.group("sep")) or not _ALPHA_WORD.fullmatch(first):
        return end
    for _ in range(_MAX_PHRASE_WORDS):
        word = _PHRASE_WORD.match(text, end)
        if word is None:
            break
        end = word.end()
    return end


_PIN = (
    r"pin(?:['’]?(?:im|imiz|i))?"
    r"(?:\s{1,3}(?:code|number|no|kodu|kodum|kodumuz|kod|numarası|numaram))?"
)
_CVV = (
    r"(?:cvv2?|cvc2?|güvenlik\s{1,3}kodu|guvenlik\s{1,3}kodu|security\s{1,3}code)"
    r"(?:\s{1,3}(?:code|kodu|no|number))?"
)
_OTP = (
    r"(?:otp|one[- ]time\s{1,3}(?:password|passcode|code|pin)"
    r"|tek\s{1,3}kullanımlık\s{1,3}(?:şifre|kod|parola)\w{0,12}"
    r"|(?:doğrulama|dogrulama|onay)\s{1,3}kod\w{0,12}"
    r"|(?:sms|verification|confirmation|authentication|auth|login|2fa|mfa)\s{1,3}(?:code|kodu|kod))"
)

DETECTORS: list[Detector] = [
    # Detector 0 is the private key scan (`_private_key_spans`), which pairs BEGIN with END.
    Detector(
        "aws_key", re.compile(B + r"(?:AKIA|ASIA|AGPA|AIDA|AROA|ANPA|ANVA|AIPA)[A-Z0-9]{16}" + E)
    ),
    Detector(
        "aws_key",
        re.compile(r"(?i)aws_secret_access_key\s{0,16}[:=]\s{0,16}[\"']?([A-Za-z0-9/+=]{40})"),
        group=1,
    ),
    Detector("api_key", re.compile(B + r"sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}+")),
    Detector("api_key", re.compile(B + r"xox[abposr]-[A-Za-z0-9-]{10,}+")),
    Detector("api_key", re.compile(B + r"AIza[0-9A-Za-z_-]{35}" + E)),
    Detector("api_key", re.compile(B + r"ya29\.[A-Za-z0-9_-]{20,}+")),
    Detector(
        "github_token",
        re.compile(B + r"(?:gh[pousr]_[A-Za-z0-9]{36,}+|github_pat_[A-Za-z0-9_]{22,}+)"),
    ),
    # The first segment is bounded so "eyJ-eyJ-eyJ-..." cannot rescan one run from every start.
    Detector(
        "jwt",
        re.compile(B + r"eyJ[A-Za-z0-9_-]{8,256}+\.[A-Za-z0-9_-]{8,}+\.[A-Za-z0-9_-]{8,}+"),
    ),
    Detector(
        "webhook",
        re.compile(
            r"(?i)\bhttps?://hooks\.slack\.com/(?:services|workflows|triggers)/[A-Za-z0-9/_-]{8,}+"
        ),
    ),
    Detector(
        "webhook",
        re.compile(
            r"(?i)\bhttps?://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api(?:/v\d{1,2})?"
            r"/webhooks/\d{5,}/[A-Za-z0-9_-]{16,}+"
        ),
    ),
    Detector(
        "basic_auth",
        re.compile(
            r"(?i)authorization[\"']?\s{0,3}[:=]\s{0,3}[\"']?basic\s{1,8}"
            r"([A-Za-z0-9+/_-]{6,}+={0,2})"
        ),
        group=1,
    ),
    Detector(
        "basic_auth",
        re.compile(r"(?<!\w)(?i:basic)\s{1,8}([A-Za-z0-9+/]{8,}+={0,2})(?![\w+/=])"),
        group=1,
        valid=basic_userpass,
    ),
    Detector(
        "bearer_token", re.compile(r"(?i)\bbearer\s{1,8}([A-Za-z0-9._~+/-]{16,}+=*)"), group=1
    ),
    Detector(
        "otp",
        re.compile(rf"(?i)(?<!\w){_OTP}(?!\w){_Q}{SEP}{_Q}(\d{{4,8}}|\d{{3}}[ -]\d{{3}})(?!\d)"),
        group=1,
    ),
    Detector("pin", re.compile(rf"(?i)(?<!\w){_PIN}(?!\w){_Q}{SEP}{_Q}(\d{{4,8}})(?!\d)"), group=1),
    Detector("cvv", re.compile(rf"(?i)(?<!\w){_CVV}(?!\w){_Q}{SEP}{_Q}(\d{{3,4}})(?!\d)"), group=1),
    Detector(
        "password",
        re.compile(
            r"(?i)(?<![A-Za-z0-9+.-])[a-z][a-z0-9+.-]{0,31}+://[^/\s:@]{1,255}:([^@\s/]++)@"
        ),
        group=1,
    ),  # URL credentials; anchored at the start of the scheme run
    Detector(
        "password",
        re.compile(
            r"(?i)(?<!\w)(?:passphrase|pass[- ]phrase|passcode|seed phrase|recovery phrase|mnemonic"
            r"|parola cümlesi|şifre cümlesi)(?!\w)"
            + _Q
            + SEP1
            + _Q
            + r"((?:[^\n\"'`\[\].!?]|[.!?](?=\S)){1,256})"
        ),
        group=1,
    ),  # passphrase forms take the rest of the sentence or line
    Detector(
        "password",
        re.compile(
            r"(?i)(?<!\w)(?:password|passwd|pwd|(?:şifre|sifre|parola)\w{0,12}+)(?!\w)?"
            + _Q
            + rf"(?P<sep>{SEP1}){_Q}(?P<val>[^\s\"',;:=]+)"
        ),
        group="val",
        extend=_extend_phrase,
    ),
    Detector(
        "password",
        re.compile(
            r"(?i)(?<!\w)(?:şifre|sifre|parola)\w{0,12}+\s{1,8}(?=[^\s\"',;]*\d)([^\s\"',;]++)"
        ),
        group=1,
    ),  # Turkish without a separator: "parolası 1234abcd" (a value with a digit)
    Detector(
        "password",
        re.compile(
            r"(?i)(?<![A-Za-z0-9])pass(?!\w)"
            + _Q
            + r"\s{0,4}[:=]\s{0,8}"
            + _Q
            + r"([^\s\"',;]{6,}+)"
        ),
        group=1,
        valid=credential_like,
    ),  # "pass: hunter22"; "Boarding pass: 12A" and "had to pass: the ball" stay
    Detector(
        "api_key",
        re.compile(
            r"(?i)\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|secret[_-]?key|client[_-]?secret)"
            r"\s{0,16}[:=]\s{0,16}[\"']?([A-Za-z0-9._~+/-]{8,}+)"
        ),
        group=1,
    ),
    Detector("api_key", re.compile(B + r"glpat-[A-Za-z0-9_-]{20,}+")),
    Detector(
        "secret",
        re.compile(
            r"(?i)(?<![A-Za-z0-9])(?:secret|token)(?!\w)"
            + _Q
            + r"\s{0,4}[:=]\s{0,8}"
            + _Q
            + r"([^\s\"',;]{6,}+)"
        ),
        group=1,
        valid=credential_like,
    ),  # "token: abcd1234efgh"; a sentence about tokens has no value after the colon
    Detector(
        "secret",
        re.compile(r"(?i)\b(?:key|token|secret)\b\W{0,3}([0-9a-f]{32,}+)" + E),
        group=1,
    ),  # hex secrets after a context word; bare hashes stay (they are not secrets)
    Detector(
        "passport",
        re.compile(
            r"(?i)(?<!\w)(?:pasaport|passport)(?:\s{1,3}(?:no|number|numarası|numaram))?(?!\w)"
            + SEP
            + r"([A-Z]\d{7,8}|\d{9})(?![A-Za-z0-9])"
        ),
        group=1,
    ),
    Detector(
        "iban",
        re.compile(
            r"(?i)(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{4}){2,7}(?:[ -]?[A-Z0-9]{1,3})?"
            r"(?![A-Za-z0-9])"
        ),
        valid=iban_ok,
        trim=True,
        min_len=15,
    ),
    Detector(
        "card_number",
        re.compile(r"(?<![\d-])\d(?:[ .-]?\d){12,18}(?![\d-])"),
        valid=luhn_ok,
        trim=True,
        min_len=13,
    ),
    Detector(
        "national_id",
        re.compile(r"(?<!\d)[1-9](?:[ .-]?\d){10}(?!\d)"),
        valid=tckn_ok,
    ),
    Detector("secret", re.compile(B + r"[A-Za-z0-9+/_=-]{32,}+" + E), valid=high_entropy),
]

# Context words that must occur (in text folded by `_fold`) for a detector to be worth running;
# one entry per detector above, in order. Detectors without context words always run.
_NEEDLES: list[tuple[str, ...]] = [
    ("akia", "asia", "agpa", "aida", "aroa", "anpa", "anva", "aipa"),  # aws_key
    ("aws_secret",),
    ("sk-",),
    ("xox",),
    ("aiza",),
    ("ya29.",),
    ("ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_"),
    ("eyj",),
    ("hooks.slack.com",),
    ("discord",),
    ("authorization",),
    ("basic",),
    ("bearer",),
    ("otp", "one-time", "one time", "tek kullan", "kod", "code", "2fa", "mfa"),
    ("pin",),
    ("cvv", "cvc", "kodu", "security"),
    ("://",),
    ("pass", "seed phrase", "recovery phrase", "mnemonic", "parola", "fre cümlesi"),
    ("pass", "pwd", "fre", "parola"),
    ("fre", "parola"),
    ("pass",),
    ("api", "token", "secret"),
    ("glpat-",),
    ("secret", "token"),
    ("key", "token", "secret"),
    ("pasaport", "passport"),
    (),  # iban
    (),  # card_number
    (),  # national_id
    (),  # secret (entropy)
]
DETECTORS = [replace(d, needles=n) for d, n in zip(DETECTORS, _NEEDLES, strict=True)]


def _fold(text: str) -> str:
    """Lower-case for the needle test; Turkish dotted/dotless i count as i (as `re.I` does)."""
    return text.replace("İ", "i").replace("ı", "i").lower()


MARKER = re.compile(r"\[REDACTED:[a-z_]+\]")

_PEM_BEGIN = re.compile(r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----")
_PEM_END = re.compile(r"-----END [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----")
_PEM_UNTERMINATED_CHARS = 16_384  # a BEGIN line without END: this much of what follows goes too


def _private_key_spans(text: str) -> list[Span]:
    """BEGIN..END private key blocks (PEM, OpenSSH, PGP); one pass, each footer used once."""
    if "-----BEGIN " not in text:
        return []
    footers = [m.span() for m in _PEM_END.finditer(text)]
    spans: list[Span] = []
    pos = j = 0
    for m in _PEM_BEGIN.finditer(text):
        if m.start() < pos:
            continue
        while j < len(footers) and footers[j][0] < m.end():
            j += 1
        if j < len(footers):
            end = footers[j][1]
        else:  # truncated paste: the key body follows, there is no END line
            end = min(len(text), m.end() + _PEM_UNTERMINATED_CHARS)
        spans.append((m.start(), end, 0, "private_key"))
        pos = end
    return spans


_MAX_TRIES = 8  # a card has 13 to 19 digits: no more candidate cuts than that can be valid


def _valid_prefix(target: str, valid: Validator, min_len: int = 0) -> int | None:
    """Length of the longest prefix of `target`, ending at a group boundary, that is valid.

    A greedy match can swallow a following word or number ("... 1111 2026");
    trying shorter prefixes keeps the checksum detectors from missing it. Only used
    for patterns whose matches are bounded (cards, ids, IBANs: under 60 characters).
    """
    ends = [len(target)]
    for i in range(len(target) - 1, max(0, min_len - 1), -1):
        if target[i] in " .-":
            ends.append(i)
            if len(ends) >= _MAX_TRIES:
                break
    for end in ends:
        if valid(target[:end].rstrip(" .-")):
            return len(target[:end].rstrip(" .-"))
    return None


def _spans(text: str) -> list[Span]:
    """Every redaction span in `text`, from every detector, in no particular order."""
    spans = _private_key_spans(text)
    marks = [m.span() for m in MARKER.finditer(text)] if "[REDACTED:" in text else []
    mark_starts = [s for s, _ in marks]

    def in_marker(pos: int) -> bool:
        i = bisect_right(mark_starts, pos) - 1
        return i >= 0 and pos < marks[i][1]

    folded = _fold(text)
    for order, det in enumerate(DETECTORS, start=1):
        if det.needles and not any(w in folded for w in det.needles):
            continue
        for m in det.pattern.finditer(text):
            start, end = m.span(det.group)
            if start < 0:
                continue
            if det.extend is not None:
                end = det.extend(text, m, end)
            while end > start and text[end - 1].isspace():
                end -= 1
            if end <= start or (marks and in_marker(start)):
                continue
            if det.valid is not None:
                target = text[start:end]
                if det.trim:
                    cut = _valid_prefix(target, det.valid, det.min_len)
                    if cut is None:
                        continue
                    end = start + cut
                elif not det.valid(target):
                    continue
            spans.append((start, end, order, det.kind))
    return spans


def _merge(spans: list[Span]) -> list[Span]:
    """Union of overlapping spans; the earliest detector among them names the kind."""
    spans.sort()
    merged: list[Span] = []
    for start, end, order, kind in spans:
        if merged and start < merged[-1][1]:
            s, e, o, k = merged[-1]
            merged[-1] = (s, max(e, end), *((order, kind) if order < o else (o, k)))
        else:
            merged.append((start, end, order, kind))
    return merged


def scrub(text: str) -> tuple[str, int]:
    """Return (text with secrets replaced by [REDACTED:<kind>], number of redactions)."""
    n = len(text)
    window = max(1, policy.peek("limits.scrub_window_chars", MAX_SCRUB_CHARS))
    if n <= window:
        spans = _spans(text)
    else:
        step = max(1, window - min(SCRUB_OVERLAP_CHARS, window // 2))
        spans = []
        pos = 0
        while True:
            end = min(n, pos + window)
            spans += [(s + pos, e + pos, o, k) for s, e, o, k in _spans(text[pos:end])]
            if end == n:
                break
            pos += step
    if not spans:
        return text, 0
    merged = _merge(spans)
    out: list[str] = []
    last = 0
    for start, end, _, kind in merged:
        out.append(text[last:start])
        out.append(f"[REDACTED:{kind}]")
        last = end
    out.append(text[last:])
    return "".join(out), len(merged)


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
