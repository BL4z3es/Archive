import math

import pytest

from archive.config import Settings
from archive.contracts import Embedder
from archive.embed import FakeEmbedder, from_spec, load
from archive.embed.fastembed_impl import FastEmbedEmbedder
from archive.embed.registry import RegistryError, parse_embedder_id, slug


def cos(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


async def test_fake_is_deterministic_normalized_and_protocol():
    e = FakeEmbedder()
    assert isinstance(e, Embedder) and e.dim == 64 and e.embedder_id == "fake-hash@1:64"
    a = await e.embed_query("Deniz lives in Ankara")
    assert a == await e.embed_query("Deniz lives in Ankara")
    assert math.isclose(sum(x * x for x in a), 1.0, rel_tol=1e-9)
    docs = await e.embed_documents(["x", "y", ""])
    assert len(docs) == 3 and all(len(v) == 64 for v in docs)


async def test_fake_similarity_tracks_shared_words_and_turkish_case():
    e = FakeEmbedder(128)
    q = await e.embed_query("İSTANBUL")
    assert cos(q, await e.embed_query("istanbul")) > 0.99
    near = cos(await e.embed_query("Deniz lives in Ankara"), await e.embed_query("Deniz Ankara"))
    far = cos(await e.embed_query("Deniz lives in Ankara"), await e.embed_query("quantum tea pot"))
    assert near > far


def test_load_and_specs():
    assert load(Settings(_env_file=None, embedder="fake")).embedder_id == "fake-hash@1:64"
    assert from_spec("fake:32").dim == 32
    fe = from_spec("fastembed:intfloat/multilingual-e5-small:384")
    assert isinstance(fe, FastEmbedEmbedder) and fe.embedder_id.endswith(":384")
    with pytest.raises(ValueError):
        from_spec("nope")
    with pytest.raises(ValueError):
        from_spec("fastembed:model-without-dim")


def test_slug_is_safe_short_and_distinct():
    ids = [
        "intfloat/multilingual-e5-small@faf4aa4225822f3bc6376869cb1164e8e3feedd0:384",
        "intfloat/multilingual-e5-small@abc124:384",
        "x" * 300 + "@r:8",
        'evil"; DROP TABLE memories; --@1:4',
    ]
    slugs = [slug(i) for i in ids]
    assert len(set(slugs)) == len(slugs)
    for s in slugs:
        assert s.startswith("emb_") and len(s + "_entities") <= 63
        assert all(c.isalnum() or c == "_" for c in s) and s == s.lower()


def test_parse_embedder_id():
    assert parse_embedder_id("intfloat/e5@rev1:384") == ("intfloat/e5", "rev1", 384)
    with pytest.raises(RegistryError):
        parse_embedder_id("no-dim")


async def test_fastembed_import_is_lazy():
    fe = FastEmbedEmbedder("intfloat/multilingual-e5-small", 384)
    assert fe._query_prefix == "query: " and fe._doc_prefix == "passage: "


def test_fastembed_spec_with_revision():
    fe = from_spec(
        "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2@faf4aa4225822f3bc6376869cb1164e8e3feedd0:384"
    )
    assert fe.model_name == "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    assert fe.embedder_id.endswith("@faf4aa4225822f3bc6376869cb1164e8e3feedd0:384")


def test_fastembed_cache_follows_hf_home(monkeypatch):
    from archive.embed.fastembed_impl import default_cache_dir

    monkeypatch.delenv("FASTEMBED_CACHE_PATH", raising=False)
    monkeypatch.setenv("HF_HOME", "/srv/archive/data/models")
    assert default_cache_dir() == "/srv/archive/data/models/fastembed"
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", "/x")
    assert default_cache_dir() == "/x"


def test_short_revision_refused_before_download():
    from archive.embed.fastembed_impl import EmbedderUnavailable

    with pytest.raises(EmbedderUnavailable):
        from_spec(
            "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2@faf4aa4:384"
        )
