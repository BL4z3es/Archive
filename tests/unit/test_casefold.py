import unicodedata

import pytest

from archive.graph.casefold import fold, fold_all


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("İSTANBUL", "istanbul"),
        ("IŞIK", "ışık"),
        ("Iğdır", "ığdır"),
        ("İzmir", "izmir"),
        ("DİYARBAKIR", "diyarbakır"),
        ("Straße", "STRASSE"),
        ("ÇAĞLAR", "çağlar"),
    ],
)
def test_pairs_fold_equal(a, b):
    assert fold(a) == fold(b)


def test_decomposed_dotted_i_and_nfc():
    decomposed = "i̇stanbul"  # what lower('İstanbul') gives in some locales
    assert fold(decomposed) == "istanbul"
    assert fold(unicodedata.normalize("NFD", "çiğdem")) == fold("ÇİĞDEM")


def test_idempotent_and_list():
    for s in ["İstanbul'a taşındı", "IŞIK", "Mixed English ve Türkçe"]:
        assert fold(fold(s)) == fold(s)
    assert fold_all(["A", "İ"]) == ["a", "i"]


def test_keeps_other_letters():
    assert fold("Şükrü Öğüt") == "şükrü öğüt"
