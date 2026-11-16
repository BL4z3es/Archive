"""Token counting. Default is a conservative, dependency-free estimate.

CharTokenCounter: ceil(len(text) / chars_per_token). 3.5 chars per token
over-counts English and roughly matches Turkish (agglutinative, more tokens
per word), so budgets err on the safe side. A model-exact counter can be
injected anywhere a TokenCounter is accepted.
"""

import math


class CharTokenCounter:
    def __init__(self, chars_per_token: float = 3.5) -> None:
        if chars_per_token <= 0:
            raise ValueError("chars_per_token must be > 0")
        self.chars_per_token = chars_per_token

    def count(self, text: str) -> int:
        if not text:
            return 0
        return math.ceil(len(text) / self.chars_per_token)


DEFAULT_COUNTER = CharTokenCounter()
