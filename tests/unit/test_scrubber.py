"""Scrubber corpus (RULES R9): every positive redacted, every negative untouched."""

import pytest

from archive.commit.scrubber import iban_ok, luhn_ok, scrub, scrub_value, tckn_ok

POSITIVES = [
    ("my key is AKIAIOSFODNN7EXAMPLE ok", "aws_key"),
    ("ASIAY34FZKBOKMUTVV7A temporary", "aws_key"),
    ("aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "aws_key"),
    ("export OPENAI=sk-proj-abcdefghijklmnopqrstuvwxyz0123456789", "api_key"),
    ("anthropic: sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWx-yz_0123", "api_key"),
    ("old style sk-1234567890abcdefghijABCDEFGHIJ", "api_key"),
    ("slack xoxb-123456789012-abcdefghijkl", "api_key"),
    ("google AIzaSyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q", "api_key"),
    ("ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij12", "github_token"),
    ("token github_pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz", "github_token"),
    ("gho_abcdefghijklmnopqrstuvwxyzABCDEFGHIJ", "github_token"),
    (
        "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0."
        "dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
        "jwt",
    ),
    ("Authorization: Bearer abcdef0123456789ABCDEFxyz", "bearer_token"),
    ("password: hunter2", "password"),
    ("Password = Tr0ub4dor&3", "password"),
    ("the password is CorrectHorse", "password"),
    ("wifi şifre: Kedi1234", "password"),
    ("şifrem şu: ankara06", "password"),
    ("parola=gizli_parola_99", "password"),
    ("pwd: x9y8z7", "password"),
    ("IBAN: TR33 0006 1005 1978 6457 8413 26 adlı hesaba", "iban"),
    ("TR330006100519786457841326 numaralı IBAN", "iban"),
    ("German IBAN DE89 3704 0044 0532 0130 00 please", "iban"),
    ("GB82 WEST 1234 5698 7654 32 is the account", "iban"),
    ("kart 4111 1111 1111 1111 son kullanma 2026", "card_number"),
    ("card 5500-0000-0000-0004", "card_number"),
    ("visa 4012888888881881", "card_number"),
    ("amex 378282246310005", "card_number"),
    ("Kartım 5555 5555 5555 4444 ile ödedim", "card_number"),
    ("TC kimlik no 10000000146 olarak kayıtlı", "national_id"),
    ("kimlik: 12345678950", "national_id"),
    ("TCKN 11111111110", "national_id"),
    (
        "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA\n-----END RSA PRIVATE KEY-----",
        "private_key",
    ),
    (
        "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXk\n-----END OPENSSH PRIVATE KEY-----",
        "private_key",
    ),
    ("-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\n-----END PRIVATE KEY-----", "private_key"),
    ("deploy token Zq8xV2mN7pL4kR9tW3yH6bJ1cF5gD0sA", "secret"),
    ("secret=aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3z", "secret"),
    ("api key 9fK2mPq8XvL3nR7tY1wZ5cB0dH4jG6sQ8eA", "secret"),
    ("hook https://hooks.example.test/T00/B00/Xy7Zk2Lm9Np4Qr8St3Uv6Wx1Yz5Ab0Cd", "secret"),
    ("Bearer tok_live_51HxYzABCDEFGHIJ", "bearer_token"),
    ("ödeme kartı: 4242424242424242", "card_number"),
    ("my IBAN is FR14 2004 1010 0505 0001 3M02 606", "iban"),
    ("my password is: hunter2", "password"),
    ("wifi şifresi: KediMama2024", "password"),
    ("ev parolası 1234abcd", "password"),
    ("şifremiz = Gizli42", "password"),
    ("db postgres://admin:S3cr3tPass@db.example.test/app", "password"),
    ("config api_key: abcd1234efgh", "api_key"),
    ("ACCESS_TOKEN=Zx9-abc.def_123", "api_key"),
    ("gitlab glpat-AbCdEfGhIjKlMnOpQrSt12", "api_key"),
    ("iban tr33 0006 1005 1978 6457 8413 26", "iban"),
    ("IBAN TR33-0006-1005-1978-6457-8413-26", "iban"),
    ("api key 6c4e1d3b9a8f7e6d5c4b3a2f1e0d9c8b", "secret"),
    ("token: 0123456789abcdef0123456789abcdef01234567", "secret"),
]

NEGATIVES = [
    "Deniz 2026'da İstanbul'a taşındı.",
    "Toplantı 14:30'da, 3. katta.",
    "Telefonum 0532 123 45 67, akşam ara.",
    "05321234567 numarasını kaydet.",
    "Fiyat 1.250,00 TL, KDV dahil.",
    "Sipariş no 12345678901 kargoya verildi.",
    "Doğum tarihi 06.11.2001.",
    "TEKNOFEST 2026 finalleri Ağustos'ta.",
    "Ankara'dan İzmir'e 580 km.",
    "The meeting is at 10:00 in room 4111.",
    "Order 4111 1111 1111 1112 was cancelled.",
    "Commit 3f2c1e9a7b6d5c4e3f2a1b0c9d8e7f6a5b4c3d2e fixed it.",
    "Memory id 6f1c2e8a-3b4d-4e5f-9a0b-1c2d3e4f5a6b is stale.",
    "Deniz forgot her password yesterday.",
    "Şifremi unuttum, sıfırlamam lazım.",
    "Parola politikası 12 karakter istiyor.",
    "The password policy needs 12 characters.",
    "Use the sk-learn library for this.",
    "We bought 3 tickets for 450 TL each.",
    "Plaka 06 ABC 123 olan araç.",
    "Posta kodu 06800, Çankaya.",
    "Version 1.2.3-beta.4 shipped.",
    "ISBN 978-3-16-148410-0 is the book.",
    "Bearer of good news, Ayla arrived.",
    "TR is short for Türkiye.",
    "Room TR12 is booked.",
    "Score was 98765 points.",
    "Sınav notu 85, ortalama 72.",
    "Koordinatlar 39.9334, 32.8597.",
    "İki bin yirmi altı yılında 2 araba aldık.",
    "Ders kodu BLM2041, şube 3.",
    "Saat 23:59'da son teslim.",
    "The ratio is 3:2 and 16:9 screens.",
    "Kat 5, daire 12, kapı kodu yok.",
    "Ayla'nın numarası +90 312 555 01 23.",
    "SHA256 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 empty.",
    "Uçuş TK2124 saat 07:45'te kalkıyor.",
    "100000000000 is a big round number.",
    "Hesap özeti 30 Kasım'da gelir.",
    "Folder /home/deniz/projects/archive/tests is clean.",
    "github.com/deniz/robot-arm reposu açık.",
    "aws region eu-central-1 seçildi.",
    "[REDACTED:api_key] was already removed.",
    "Boarding pass: 12A, gate 7.",
    "We had to pass: the ball was out.",
    "Şifremi unuttum, yeni şifre alacağım.",
]


@pytest.mark.parametrize(("text", "kind"), POSITIVES)
def test_positive_redacted(text, kind):
    out, n = scrub(text)
    assert n >= 1, out
    assert f"[REDACTED:{kind}]" in out, out


@pytest.mark.parametrize("text", NEGATIVES)
def test_negative_untouched(text):
    assert scrub(text) == (text, 0)


def test_known_safe_side_false_positive():
    # "password is <word>" redacts <word> even when it is not a secret: accepted (R9 first).
    assert scrub("The password is required.")[1] == 1


def test_corpus_size():
    assert len(POSITIVES) >= 40 and len(NEGATIVES) >= 40


def test_secret_value_gone_and_context_kept():
    out, _ = scrub("wifi şifre: Kedi1234 ve IBAN TR33 0006 1005 1978 6457 8413 26.")
    assert "Kedi1234" not in out and "1978" not in out
    assert out.startswith("wifi şifre: [REDACTED:password] ve IBAN [REDACTED:iban]")


def test_idempotent():
    text = " ".join(t for t, _ in POSITIVES)
    once, n = scrub(text)
    assert n >= len(POSITIVES)
    assert scrub(once) == (once, 0)


def test_scrub_value_nested():
    value, n = scrub_value({"a": ["password: x1", {"b": "AKIAIOSFODNN7EXAMPLE"}], "n": 3})
    assert n == 2 and value["n"] == 3 and "x1" not in str(value)


def test_validators():
    assert luhn_ok("4111111111111111") and not luhn_ok("4111111111111112")
    assert tckn_ok("10000000146") and not tckn_ok("10000000147")
    assert iban_ok("TR330006100519786457841326") and not iban_ok("TR330006100519786457841327")
