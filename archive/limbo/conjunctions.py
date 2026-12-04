"""Split "A and B" questions into one query per item (T-117 experiment, ADR-0017 draft).

"How much did I spend on car wash and parking ticket?" becomes "How much did I spend
on car wash?" and "How much did I spend on parking ticket?". Each item then gets its
own kNN seeds, so the second fact is not crowded out by the first. Each side of "and"
is at most MAX_WORDS words, stopping at a function word or punctuation. English only.
"""

from __future__ import annotations

import re

MAX_WORDS = 3
STOP = {
    "a", "an", "the", "my", "our", "your", "his", "her", "their", "of", "on", "in", "at",
    "for", "from", "to", "with", "by", "about", "did", "do", "does", "i", "we", "you",
    "is", "are", "was", "were", "have", "has", "had", "how", "what", "which", "who",
    "when", "where", "many", "much", "and", "or", "between", "both", "that", "this",
    "it", "me", "spend", "spent", "get", "got", "buy", "bought", "use", "used",
}  # fmt: skip
WORD = re.compile(r"[A-Za-z0-9'][A-Za-z0-9'\-]*")


def _side(text: str, words: list[tuple[str, int, int]]) -> int:
    """How many words (from the end of `words`) form one item: stop at a function
    word, at punctuation between words, or after MAX_WORDS."""
    n = 0
    for k in range(len(words) - 1, -1, -1):
        w, _, end = words[k]
        if n >= MAX_WORDS or w.lower() in STOP:
            break
        if n and text[end : words[k + 1][1]].strip():
            break  # "first, Tom": the comma ends the item
        n += 1
    return n


def split_and(text: str) -> list[str]:
    """Query variants with each "A and/or B" replaced by A, then by B. [] if none."""
    out: list[str] = []
    for m in re.finditer(r"\s+(?:and|or)\s+", text):
        left = [(w.group(), w.start(), w.end()) for w in WORD.finditer(text[: m.start()])]
        if not left or not text[: m.start()].rstrip()[-1:].isalnum():
            continue  # "A, and B" or a clause boundary: not a pair of items
        nl = _side(text, left)
        right_text = text[m.end() :]
        right = []
        for w in WORD.finditer(right_text):
            gap = right_text[(right[-1][2] if right else 0) : w.start()]
            if right and gap.strip():
                break  # punctuation ends the item
            if len(right) >= MAX_WORDS or w.group().lower() in STOP:
                break
            right.append((w.group(), w.start(), w.end()))
        if nl == 0 or not right:
            continue
        a0 = left[-nl][1]
        b1 = m.end() + right[-1][2]
        a = text[a0 : m.start()]
        b = text[m.end() : b1]
        out.append(text[:a0] + a + text[b1:])
        out.append(text[:a0] + b + text[b1:])
    return out
