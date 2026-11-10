"""Scrubber round 2 (T-025, H-1 and H-3): linear time, windows, off-loop accept, new coverage.

Every new detector has positives (redacted, right kind, value gone) and negatives
(ordinary text untouched): years, prices, phone-like numbers, and "pin" / "pass" /
"token" in other senses.
"""

import asyncio
import threading
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from archive.commit import scrubber, service
from archive.commit.scrubber import scrub
from archive.contracts import VerifiedOutcome

# (text, kind, the secret that must be gone)
POSITIVES = [
    # PIN
    ("PIN: 4821", "pin", "4821"),
    ("my card PIN is 4821", "pin", "4821"),
    ("PIN kodu: 482913", "pin", "482913"),
    ("pin'im 4821", "pin", "4821"),
    ("PİN 4821 olarak ayarlandı", "pin", "4821"),
    ("pin code - 7391", "pin", "7391"),
    # CVV / CVC
    ("CVV 123", "cvv", "123"),
    ("cvc: 4821", "cvv", "4821"),
    ("CVV2 = 987", "cvv", "987"),
    ("güvenlik kodu 123", "cvv", "123"),
    ("security code is 4821", "cvv", "4821"),
    # OTP and doğrulama kodu
    ("OTP: 482913", "otp", "482913"),
    ("one-time password: 123456", "otp", "123456"),
    ("doğrulama kodu 482193", "otp", "482193"),
    ("Doğrulama kodunuz: 482 193", "otp", "482 193"),
    ("DOĞRULAMA KODU: 482193", "otp", "482193"),
    ("onay kodu: 5521", "otp", "5521"),
    ("your verification code is 482913", "otp", "482913"),
    ("tek kullanımlık şifre: 998877", "otp", "998877"),
    # passwords: multi-word, `password - x`, Turkish forms, JSON
    ("password: correct horse battery staple", "password", "horse battery staple"),
    ("Password = Correct Horse Battery Staple", "password", "Horse Battery"),
    ("parola: kırmızı elma armut", "password", "elma armut"),
    ("password - x", "password", " x"),
    ("password - hunter2", "password", "hunter2"),
    ("şifresi 4821", "password", "4821"),
    ("parolası benim1234", "password", "benim1234"),
    ("my passphrase is correct horse battery staple", "password", "battery staple"),
    ("passphrase: tr0ub4dor", "password", "tr0ub4dor"),
    ("seed phrase: abandon ability able about above absent", "password", "absent"),
    ('{"password": "hunter2"}', "password", "hunter2"),
    # pass: secret: token:
    ("pass: hunter22", "password", "hunter22"),
    ("DB_PASS=Zx9!kd02", "password", "Zx9!kd02"),
    ("secret: hunter2hunter2", "secret", "hunter2hunter2"),
    ("token: abcd1234efgh", "secret", "abcd1234efgh"),
    ('{"token": "abcd1234efgh"}', "secret", "abcd1234efgh"),
    # Basic auth
    ("Authorization: Basic dXNlcjpwYXNzd29yZA==", "basic_auth", "dXNlcjpwYXNzd29yZA"),
    ("-H 'Authorization: Basic dXNlcjpwYXNz'", "basic_auth", "dXNlcjpwYXNz"),
    ("Proxy-Authorization: Basic Zm9vOmJhcg==", "basic_auth", "Zm9vOmJhcg"),
    ("sent Basic dXNlcjpwYXNzd29yZA== to the proxy", "basic_auth", "dXNlcjpwYXNzd29yZA"),
    # webhooks
    (
        "post to https://hooks.slack.com/services/T00000000/B00000000/XXXXXXXXXXXXXXXXXXXXXXXX ok",
        "webhook",
        "XXXXXXXXXXXXXXXXXXXXXXXX",
    ),
    (
        "https://discord.com/api/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz-_ABCD12",
        "webhook",
        "abcdefghijklmnopqrstuvwxyz",
    ),
    (
        "https://discordapp.com/api/v10/webhooks/123456789012345678/AbCdEfGhIjKlMnOpQrStUv",
        "webhook",
        "AbCdEfGhIjKlMnOpQrStUv",
    ),
    # spaced and dotted ids
    ("TC 123 456 789 50", "national_id", "789 50"),
    ("TC 123.456.789.50", "national_id", "456.789"),
    ("kimlik no: 123-456-789-50", "national_id", "123-456"),
    ("card 4111.1111.1111.1111", "card_number", "4111.1111"),
    ("kart 4111 1111 1111 1111 son kullanma 2026", "card_number", "4111 1111"),
    # passport and Google OAuth
    ("passport U12345678", "passport", "U12345678"),
    ("pasaport no: U12345678", "passport", "U12345678"),
    ("google ya29.a0AfH6SMBx3abcdefghijk", "api_key", "a0AfH6SMBx3abcdefghijk"),
]

NEGATIVES = [
    "The pin is on the map and I pinned 2000 items.",
    "Pin 3 is ground, pin 12 is reserved.",
    "PIN protected with 1234 items",
    "Fiyat 4821 TL, PIN yok.",
    "A pin number is required to log in.",
    "CVV is printed on the back of the card.",
    "A CVC syllable has a vowel in the middle.",
    "Güvenlik kodu istemiyoruz.",
    "Please send the OTP when it arrives.",
    "Doğrulama kodu gelmedi, tekrar dene.",
    "The verification code expires soon.",
    "Please pass the salt.",
    "Boarding pass: 12A, gate 7.",
    "We had to pass: the ball was out.",
    "We use a token ring network; each token: a frame.",
    "The token was refreshed at 10:30.",
    "Tokens: 1,2,3",
    "The secret: love.",
    "max_tokens: 4096",
    "Basic knowledge of Python is required.",
    "basic security measures apply",
    "Authorization: Bearer",
    "Slack webhooks are described at https://api.slack.com/messaging/webhooks today.",
    "See https://hooks.slack.com/ for the docs.",
    "https://discord.com/channels/123456789012345678/123456789012345679",
    "-----BEGIN PGP PUBLIC KEY BLOCK-----\nmQINBF\n-----END PGP PUBLIC KEY BLOCK-----",
    "Year 2026, price 1.250,00 TL, phone 0532 123 45 67.",
    "Tel +90 532 123 45 67 veya 0 (212) 555 01 23.",
    "Pi is 3.14159265358979 and e is 2.71828182845904.",
    "Doğum tarihi 06.11.2001, sipariş 4111 1111 1111 1112.",
    "TC no 123 456 789 51 geçersiz.",
    "Passport office opens at 9, passport photos cost 150 TL.",
    "Parola politikası 12 karakter istiyor.",
    "Şifremi unuttum, yeni şifre alacağım.",
]


@pytest.mark.parametrize(("text", "kind", "gone"), POSITIVES)
def test_positive(text, kind, gone):
    out, n = scrub(text)
    assert n == 1, out
    assert f"[REDACTED:{kind}]" in out, out
    assert gone not in out, out


@pytest.mark.parametrize("text", NEGATIVES)
def test_negative(text):
    assert scrub(text) == (text, 0)


def test_round2_corpus_size():
    assert len(POSITIVES) >= 50 and len(NEGATIVES) >= 30


def test_round2_idempotent():
    text = "\n".join(t for t, _, _ in POSITIVES)
    once, n = scrub(text)
    assert n >= len(POSITIVES) - 6  # a passphrase or a card can swallow its neighbour's label
    assert scrub(once) == (once, 0)


def test_context_kept_around_phrase():
    out, _ = scrub("Wifi password: correct horse battery staple, then restart the router.")
    assert out == "Wifi password: [REDACTED:password], then restart the router."


def test_is_form_stays_one_word():
    # "password is <word>" is the prose form: one word, not the rest of the sentence
    assert scrub("the password is wrong or expired") == (
        "the password is [REDACTED:password] or expired",
        1,
    )


def test_phrase_stops_at_label_and_line_end():
    out, n = scrub("password: alpha beta gamma\nname: Deniz")
    assert out == "password: [REDACTED:password]\nname: Deniz" and n == 1
    out, n = scrub("password: alpha beta pin: 4821")
    assert out == "password: [REDACTED:password] pin: [REDACTED:pin]" and n == 2


def test_phrase_is_capped_at_eight_words():
    out, _ = scrub("password: one two three four five six seven eight nine ten")
    assert "eight" not in out and out.endswith("] nine ten")


def test_unterminated_key_and_pgp_blocks():
    body = "\n".join("aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zAbCdEf" for _ in range(5))
    for label in ("PRIVATE KEY", "RSA PRIVATE KEY", "PGP PRIVATE KEY BLOCK"):
        full = f"before\n-----BEGIN {label}-----\n{body}\n-----END {label}-----\nafter"
        assert scrub(full) == ("before\n[REDACTED:private_key]\nafter", 1)
    cut = f"intro\n-----BEGIN PRIVATE KEY-----\n{body}\n"  # END line missing
    out, n = scrub(cut)
    assert n == 1 and out == "intro\n[REDACTED:private_key]"
    assert "aB3dE5" not in out


def test_two_keys_one_footer_each():
    one = "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----"
    out, n = scrub(f"{one} and {one}")
    assert out == "[REDACTED:private_key] and [REDACTED:private_key]" and n == 2


def test_overlapping_detectors_merge_into_one_marker():
    out, n = scrub("Authorization: Basic dXNlcjpwYXNzd29yZA== and password: hunter2")
    assert n == 2 and "hunter2" not in out and "dXNl" not in out


# ---- H-1: time ---------------------------------------------------------------------------


def adversarial(size: int) -> str:
    parts = [
        "-" * 70,
        "aB3-" * 25,
        "eyJ-" * 12,
        "sk-" * 9,
        "a.a.a.a.a.a.",
        "password: a b c d e f g h ",
        "password is ",
        "Bearer ",
        "basic aaaaaaaa ",
        "a://u:",
        "1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 ",
        "4111 1111 1111 111 ",
        "TR33 0006 1005 ",
        "token: ab12cd ",
        "pin ",
        "otp: ",
        "şifre ",
        "key " + "a" * 40 + "g ",
        "-----BEGIN PRIVATE KEY----- ",
        "-----END PRIVATE KEY----- ",
        "Merhaba dünya, bugün hava çok güzel. ",
        "\n",
    ]
    out, i, length = [], 0, 0
    while length < size:
        piece = parts[i % len(parts)]
        out.append(piece)
        length += len(piece)
        i += 1
    return "".join(out)[:size]


def best_of(text: str, runs: int = 3) -> float:
    best = float("inf")
    for _ in range(runs):
        start = time.perf_counter()
        scrub(text)
        best = min(best, time.perf_counter() - start)
    return best


LIMIT = 0.2  # the target is 50 ms; 200 ms keeps a noisy CI machine from flaking the test


def test_64kb_of_dashes_is_fast():
    assert best_of("-" * 64_000) < LIMIT
    assert best_of("-" * 65_536) < LIMIT


def test_64kb_adversarial_mix_is_fast():
    assert best_of(adversarial(65_536)) < LIMIT


@pytest.mark.parametrize(
    "unit", ["-", "aB3-", "eyJ-", "sk-", "a.a.", "1 ", "password: a ", "://", "Bearer ", "pin "]
)
def test_run_families_are_linear(unit, monkeypatch):
    monkeypatch.setattr(scrubber, "MAX_SCRUB_CHARS", 10**9)  # one window: expose the scaling
    small, large = unit * (20_000 // len(unit)), unit * (80_000 // len(unit))
    t_small, t_large = best_of(small), best_of(large)
    assert t_large < max(LIMIT * 2, 12 * t_small), (t_small, t_large)  # 4x text, not 16x time


def test_dashes_and_markers_cost_little_extra():
    # a redaction every few characters must not make building the output quadratic
    text = "AKIAIOSFODNN7EXAMPLE " * 3000
    out, n = scrub(text)
    assert n == 3000 and "AKIA" not in out
    assert best_of(text) < LIMIT


# ---- H-1: windows ------------------------------------------------------------------------

SECRETS = [
    ("AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
    ("password: hunter2", "hunter2"),
    ("password: correct horse battery staple", "battery staple"),
    ("kart 4111 1111 1111 1111 ok", "4111 1111 1111 1111"),
    ("TC 123 456 789 50", "789 50"),
    ("Authorization: Basic dXNlcjpwYXNzd29yZA==", "dXNlcjpwYXNzd29yZA"),
    ("-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\nQEFAASC\n-----END PRIVATE KEY-----", "MIIEvQ"),
    ("deploy token Zq8xV2mN7pL4kR9tW3yH6bJ1cF5gD0sA", "Zq8xV2mN7pL4kR9tW3yH6bJ1cF5gD0sA"),
]


@pytest.mark.parametrize(("secret", "gone"), SECRETS)
def test_secret_at_every_offset_across_window_cuts(secret, gone, monkeypatch):
    monkeypatch.setattr(scrubber, "MAX_SCRUB_CHARS", 400)
    monkeypatch.setattr(scrubber, "SCRUB_OVERLAP_CHARS", 160)
    filler = "lorem ipsum dolor sit amet, "
    for offset in range(0, 1300, 3):
        pad = (filler * 60)[:offset]
        out, n = scrub(f"{pad} {secret}\n{filler * 4}")
        assert gone not in out, (offset, out[offset - 5 : offset + 60])
        assert n == 1, (offset, n)


def test_long_text_is_scrubbed_not_skipped(monkeypatch):
    monkeypatch.setattr(scrubber, "MAX_SCRUB_CHARS", 1000)
    monkeypatch.setattr(scrubber, "SCRUB_OVERLAP_CHARS", 300)
    text = ("safe words here. " * 100 + "AKIAIOSFODNN7EXAMPLE ") * 7
    out, n = scrub(text)
    assert "AKIA" not in out and n == 7
    assert out.count("safe words here. ") == 700


def test_windowed_result_equals_single_pass_without_boundary_secrets(monkeypatch):
    text = ("Deniz 2026'da İstanbul'a taşındı. password: hunter2. " * 200) + "end"
    whole = scrub(text)
    monkeypatch.setattr(scrubber, "MAX_SCRUB_CHARS", 2000)
    monkeypatch.setattr(scrubber, "SCRUB_OVERLAP_CHARS", 500)
    assert scrub(text) == whole


def test_defaults_are_sane():
    assert 0 < scrubber.SCRUB_OVERLAP_CHARS < scrubber.MAX_SCRUB_CHARS
    big = "x " * 50_000 + "AKIAIOSFODNN7EXAMPLE" + " y" * 50_000  # 200 KB: three windows
    out, n = scrub(big)
    assert n == 1 and "AKIA" not in out


# ---- accept runs the scrubber off the event loop ----------------------------------------------


class _Conn:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, *exc):
        return False


async def test_accept_scrubs_in_a_worker_thread(monkeypatch):
    seen: dict[str, int] = {}
    real = service.scrub_outcome

    def spy(outcome):
        seen["thread"] = threading.get_ident()
        return real(outcome)

    async def fake_enqueue(conn, kind, payload, key):
        seen["payload"] = str(payload)
        return "00000000-0000-0000-0000-000000000001", True

    monkeypatch.setattr(service, "scrub_outcome", spy)
    monkeypatch.setattr(service.jobs, "enqueue_or_get", fake_enqueue)
    tenant = SimpleNamespace(pool=SimpleNamespace(connection=lambda: _Conn()))
    outcome = VerifiedOutcome(
        outcome_id="o-thread",
        verified_by="user",
        occurred_at=datetime(2026, 11, 1, tzinfo=UTC),
        summary="the key is AKIAIOSFODNN7EXAMPLE",
        learnings=[],
    )
    await service.commit(tenant, outcome)
    assert seen["thread"] != threading.get_ident()
    assert "AKIAIOSFODNN7EXAMPLE" not in seen["payload"]


async def test_accept_does_not_stall_the_loop(monkeypatch):
    async def fake_enqueue(conn, kind, payload, key):
        return "00000000-0000-0000-0000-000000000002", True

    monkeypatch.setattr(service.jobs, "enqueue_or_get", fake_enqueue)
    tenant = SimpleNamespace(pool=SimpleNamespace(connection=lambda: _Conn()))
    outcome = VerifiedOutcome(
        outcome_id="o-big",
        verified_by="user",
        occurred_at=datetime(2026, 11, 1, tzinfo=UTC),
        summary=adversarial(60_000),
        learnings=[],
    )
    worst = 0.0

    async def ticker():
        nonlocal worst
        last = time.perf_counter()
        while True:
            await asyncio.sleep(0.005)
            now = time.perf_counter()
            worst = max(worst, now - last)
            last = now

    task = asyncio.create_task(ticker())
    await asyncio.sleep(0.02)
    await service.commit(tenant, outcome)
    task.cancel()
    assert worst < 0.15, worst  # before the fix this input blocked the loop for seconds


@pytest.mark.parametrize(
    "text",
    [
        '{"pin":"4821"}',
        '{"pin": "4821"}',
        "{'pin': '4821'}",
        'PIN: "4821"',
        'PIN is "4821"',
        "PIN '4821'",
        '{"cvv":"123"}',
        '{"otp":"123456"}',
        '"doğrulama kodu": "482193"',
    ],
)
def test_quoted_numeric_values_are_redacted(text):
    out, count = scrub(text)
    assert count == 1, (text, out)
    assert not any(d in out for d in ("4821", "123456", "482193", '"123"'))
