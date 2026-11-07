"""Turkish-aware case folding for matching (RULES R15).

`fold(s)`: Unicode NFC, then `İ`, `I`, `ı` all become `i`, then `str.casefold()`,
then U+0307 (combining dot above) is removed. Dotted and dotless i collapse to
one letter on purpose: lossy, symmetric, and right for matching mixed Turkish
and English text. Every `*_folded` column is written with this function, and
every full-text or trigram query is folded with it first.
"""

from __future__ import annotations

import unicodedata

_I_FORMS = str.maketrans({"İ": "i", "I": "i", "ı": "i"})


def fold(s: str) -> str:
    return unicodedata.normalize("NFC", s).translate(_I_FORMS).casefold().replace("̇", "")


def fold_all(items: list[str]) -> list[str]:
    return [fold(x) for x in items]
