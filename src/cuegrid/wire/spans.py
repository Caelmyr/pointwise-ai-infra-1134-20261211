"""Half-open positions in the archived bit address space."""
from dataclasses import dataclass

from .documents import TAPE_LIMIT
from .fields import Invalid, bound


@dataclass(frozen=True)
class BitSpan:
    start: int
    end: int

    def __post_init__(self):
        if not 0 <= self.start < self.end <= TAPE_LIMIT * 8:
            raise Invalid('bit interval lies outside the tape or is empty')

    @classmethod
    def parse(cls, pair):
        if not isinstance(pair, list) or len(pair) != 2:
            raise Invalid('bit span requires two positions')
        start, end = (bound(item, 0, TAPE_LIMIT * 8, 'bit position') for item in pair)
        return cls(start, end)

    def view(self):
        return [self.start, self.end]

    def byte_cover(self):
        return self.start // 8, (self.end + 7) // 8

    def bits(self, tape):
        if self.end > len(tape) * 8:
            raise Invalid('evidence extends beyond the recorded tape')
        return ''.join(str((tape[position // 8] >> (7 - position % 8)) & 1)
                       for position in range(self.start, self.end))

    def fragment(self, raw):
        if self.end > len(raw) * 8:
            raise Invalid('evidence extends beyond the recorded tape')
        first, last = self.byte_cover()
        return raw[first:last]

    def intersects(self, other):
        return self.start < other.end and other.start < self.end

    def includes(self, bit):
        return self.start <= bit < self.end

    @property
    def width(self):
        return self.end - self.start
