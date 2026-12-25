"""Chance that depends on the place: what happens to one house must not change the houses at the other end of the town."""

from __future__ import annotations

import random
from collections import Counter


class Dice(random.Random):
    """The same place gets the same luck, whatever stands elsewhere."""

    def __new__(cls, base: object):
        return super().__new__(cls)

    def __init__(self, base: object):
        self.base = str(base)
        super().__init__(self.base)

    def at(self, *where: float) -> "Dice":
        """From here on the luck of this place."""
        self.seed("/".join([self.base, *(str(round(v)) for v in where)]))
        return self

    def of(self, what: str) -> random.Random:
        """Luck of its own for a thing there is one of in the whole town, as the houses to choose from."""
        return random.Random(f"{self.base}/{what}")


class Used(Counter):
    """How often a house stands in a cell of the map already."""

    @staticmethod
    def cell(x: float, y: float) -> tuple[int, int]:
        return int(x) >> 8, int(y) >> 8
