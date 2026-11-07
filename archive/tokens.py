"""Default TokenCounter: a conservative character estimate (ARCHITECTURE §7).

`ceil(len(text) / 3.5)` overestimates for typical English and Turkish text,
so a pack that fits by this count fits a real tokenizer too (UNVERIFIED for
every model; the Model Router can inject a model-specific counter).
"""

from __future__ import annotations

import math


class CharEstimateCounter:
    chars_per_token = 3.5

    def count(self, text: str) -> int:
        return math.ceil(len(text) / self.chars_per_token) if text else 0
