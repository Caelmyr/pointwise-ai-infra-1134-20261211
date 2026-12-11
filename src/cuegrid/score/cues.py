"""Ordered cue events and the source positions that attest to them."""
from dataclasses import dataclass

from cuegrid.wire import api as wire


CODES = ('B', 'F', 'S', '-')
RAILS = ('F', 'S')
MAX_TICKS = 8192


@dataclass(frozen=True)
class Cue:
    code: str
    evidence: wire.BitSpan

    @classmethod
    def parse(cls, doc):
        values = wire.require(doc, ('code', 'bits'), 'cue evidence')
        return cls(wire.choice(values['code'], CODES, 'cue'), wire.BitSpan.parse(values['bits']))

    def record(self):
        return {'code': self.code, 'bits': self.evidence.view()}

    def span_card(self, blob):
        first, last = self.evidence.byte_cover()
        return {
            **self.record(),
            'cover_bytes': [first, last],
            'raw_hex': self.evidence.fragment(blob).hex(),
            'raw_bits': self.evidence.bits(blob),
        }


def verify_evidence(cues, size):
    lower = 0
    for item in cues:
        span = item.evidence
        if item.evidence.start < lower or span.end > size * 8:
            raise wire.Invalid('cue evidence overlaps or exceeds the physical tape')
        lower = span.end


def evidence_widths(cues):
    widths = {}
    for event in cues:
        size = str(event.evidence.width)
        widths[size] = widths.get(size, 0) + 1
    return widths
