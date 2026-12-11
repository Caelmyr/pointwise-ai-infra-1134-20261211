"""The immutable archived scene and its original recording."""
from dataclasses import dataclass

from cuegrid.wire import api as wire

from .cues import CODES, MAX_TICKS, Cue, verify_evidence


@dataclass(frozen=True)
class Tape:
    scene: str
    format: str
    cues: tuple
    raw: bytes

    def __post_init__(self):
        wire.bound(len(self.cues), 1, MAX_TICKS, 'ticks')
        verify_evidence(self.cues, len(self.raw))

    @classmethod
    def parse(cls, data):
        fields = wire.require(data, ('scene', 'format', 'cues', 'recording'), 'archived tape')
        raw = wire.from_base64(fields['recording'], wire.TAPE_LIMIT, 'tape recording')
        return cls(
            wire.name(fields['scene'], 'scene'), wire.choice(fields['format'], ('CG1', 'CG2'), 'tape format'),
            tuple(Cue.parse(entry) for entry in wire.array(fields['cues'], 1, MAX_TICKS, 'cues')), raw,
        )

    @property
    def raw_id(self):
        return wire.digest(self.raw)

    @property
    def logical_id(self):
        return wire.identity([cue.code for cue in self.cues])

    def save(self):
        return {
            'scene': self.scene, 'format': self.format,
            'cues': [cue.record() for cue in self.cues],
            'recording': wire.to_base64(self.raw),
        }

    def card(self):
        counts = dict.fromkeys(CODES, 0)
        for cue in self.cues:
            counts[cue.code] += 1
        return {
            'scene': self.scene,
            'format': self.format,
            'raw_id': self.raw_id,
            'logical_id': self.logical_id,
            'tape_bytes': len(self.raw),
            'ticks': len(self.cues),
            'counts': counts,
        }

    def lookup(self, tick):
        index = wire.bound(tick, 0, len(self.cues) - 1, 'tick')
        return {'scene': self.scene, 'tick': index, **self.cues[index].span_card(self.raw)}

    def tick_at(self, bit):
        wire.bound(bit, 0, len(self.raw) * 8 - 1, 'source bit')
        low, high = 0, len(self.cues)
        while low < high:
            pivot = (low + high) // 2
            span = self.cues[pivot].evidence
            if span.includes(bit):
                return self.lookup(pivot)
            if span.end <= bit:
                low = pivot + 1
            else:
                high = pivot
        return {'scene': self.scene, 'tick': None, 'bit': bit}

    def summarize(self, start, end):
        wire.bound(start, 0, len(self.cues) - 1, 'first tick')
        wire.bound(end, start + 1, len(self.cues), 'exclusive final tick')
        counts = dict.fromkeys(CODES, 0)
        evidence = []
        for index in range(start, end):
            cue = self.cues[index]
            counts[cue.code] += 1
            evidence.append({'tick': index, 'code': cue.code, 'bits': cue.evidence.view()})
        return {'scene': self.scene, 'window': [start, end], 'counts': counts, 'cues': evidence}

    def verify_origin(self, expected):
        if self.raw_id != wire.fingerprint(expected, 'tape digest'):
            raise wire.Conflict('archived source bytes diverged from their original digest')

    def raw_window(self, start, end):
        wire.bound(start, 0, len(self.raw) - 1, 'first source byte')
        wire.bound(end, start + 1, len(self.raw), 'exclusive final source byte')
        section = self.raw[start:end]
        return {'scene': self.scene, 'bytes': [start, end], 'payload': wire.to_base64(section),
                'raw_id': self.raw_id, 'slice_digest': wire.digest(section)}

    def range_card(self):
        first = self.cues[0].evidence.start
        last = self.cues[-1].evidence.end
        covered = sum(cue.evidence.width for cue in self.cues)
        return {'first_bit': first, 'last_bit_exclusive': last,
                'addressed_bits': covered, 'unaddressed_bits': len(self.raw) * 8 - covered}
