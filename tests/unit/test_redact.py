"""Secret redaction before memory writes (ADR-0018)."""

import pytest

from archive.service.redact import redact, redact_value


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("sk-ant-api03-abcdefghijklmnopqrstuvwxyz", "anthropic-key"),
        ("sk-proj-abcdefghijklmnopqrstuvwxyz012345", "openai-key"),
        ("ghp_abcdefghijklmnopqrstuvwxyz0123456789", "github-token"),
        ("AKIAABCDEFGHIJKLMNOP", "aws-key-id"),
        ("hf_abcdefghijklmnopqrstuvwxyzABCDEFGH", "huggingface-token"),
        ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJlLXZhbHVl", "jwt"),
        ("-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----", "private-key"),
    ],
)
def test_known_shapes(text, kind):
    out, n = redact(f"before {text} after")
    assert out == f"before [REDACTED:{kind}] after" and n == 1


def test_assignments_and_urls_keep_the_name():
    assert redact("DB_PASSWORD=hunter2hunter")[0] == "DB_PASSWORD=[REDACTED:secret]"
    assert redact('api_key: "abcdef123456"')[0] == 'api_key: "[REDACTED:secret]"'
    assert redact("postgres://bob:s3cretpw@db/x")[0] == "postgres://[REDACTED:url-credentials]@db/x"


def test_ordinary_text_is_kept():
    for text in ["the token budget is 4096 tokens", "password: is set in vault", "Şifre yok"]:
        assert redact(text) == (text, 0)


def test_nested_values():
    out, n = redact_value({"a": ["x", "AKIAABCDEFGHIJKLMNOP"], "b": 3})
    assert out == {"a": ["x", "[REDACTED:aws-key-id]"], "b": 3} and n == 1
