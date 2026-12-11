"""Binary grayscale strip read directly by the tabletop cabinet."""
from dataclasses import dataclass

from cuegrid.rig import api as rig
from cuegrid.score import api as score
from cuegrid.wire import api as wire


@dataclass(frozen=True)
class Strip:
    pixels: bytes

    def __post_init__(self):
        wire.bound(len(self.pixels), 1, score.MAX_TICKS, 'strip width')
        if set(self.pixels) - set(rig.LEVELS.values()):
            raise wire.Invalid('strip contains an electrical level unknown to the cabinet')

    def raw(self):
        return f'P5\n{len(self.pixels)} 1\n255\n'.encode('ascii') + self.pixels

    @classmethod
    def read(cls, raw):
        parts = raw.split(b'\n', 3)
        if len(parts) != 4:
            raise wire.Invalid('incomplete cabinet strip header')
        magic, dimensions, depth, pixels = parts
        if magic != b'P5' or dimensions != f'{len(pixels)} 1'.encode('ascii') or depth != b'255':
            raise wire.Invalid('incorrect cabinet strip header or width')
        return cls(pixels)

    @property
    def fingerprint(self):
        return wire.digest(self.raw())

    def pixel(self, tick):
        return self.pixels[wire.bound(tick, 0, len(self.pixels) - 1, 'strip tick')]

    def view(self):
        return {'width': len(self.pixels), 'height': 1, 'image_sha256': self.fingerprint}

    def envelope(self):
        return {**self.view(), 'media_type': 'image/x-portable-graymap', 'pgm': wire.to_base64(self.raw())}

    def histogram(self):
        counts = dict.fromkeys(rig.LEVELS.values(), 0)
        for level in self.pixels:
            counts[level] += 1
        return {str(level): count for level, count in counts.items()}

    def active_runs(self):
        previous = 0
        start = 0
        runs = []
        for tick, level in enumerate(self.pixels + b'\0'):
            if level != previous:
                if previous:
                    runs.append({'first': start, 'end': tick, 'level': previous})
                previous, start = level, tick
        return runs

    def columns(self, start, end):
        width = len(self.pixels)
        wire.bound(start, 0, width - 1, 'first strip tick')
        wire.bound(end, start + 1, width, 'last strip tick')
        return self.pixels[start:end]

    def compare(self, other):
        if len(other.pixels) != len(self.pixels):
            return {'equal_width': False, 'first_mismatch': None}
        index = next((i for i, pair in enumerate(zip(self.pixels, other.pixels)) if pair[0] != pair[1]), None)
        return {'equal_width': True, 'first_mismatch': index}
