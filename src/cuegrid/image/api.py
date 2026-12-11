"""The material transferred to the projector and kept for playback."""
from cuegrid.wire import api as wire

from .pgm import Strip
from .projection import Mounted, render


def playback(mounted):
    return {**mounted.view(), **mounted.strip.envelope(), 'levels': mounted.strip.histogram()}


def inspect(mounted, tick):
    level = mounted.strip.pixel(tick)
    return {
        'draft': mounted.draft, 'tick': tick, 'level': level,
        'image_sha256': mounted.strip.fingerprint, 'circuit': mounted.rail,
    }


def write_playback(document, path):
    from pathlib import Path

    wire.bound(document['height'], 1, 1, 'expected strip height')
    wire.choice(document['media_type'], ('image/x-portable-graymap',), 'projection media type')
    width = wire.bound(document['width'], 1, 8192, 'expected projection width')
    raw = wire.sealed_bytes(document, 'pgm', 'image_sha256', width + 32)
    strip = Strip.read(raw)
    if len(strip.pixels) != width:
        raise wire.Conflict('projection width changed before export')
    with Path(path).open('xb') as output:
        output.write(raw)
    return strip.view()


def delivered_sample(mounted, start, stop):
    columns = mounted.strip.columns(start, stop)
    return {**mounted.view(), 'interval': [start, stop], 'levels': list(columns)}


def readout(mounted, start, stop):
    sample = delivered_sample(mounted, start, stop)
    return {**sample, 'energized': sum(value > 0 for value in sample['levels']),
            'runs': [run for run in mounted.strip.active_runs() if run['first'] < stop and run['end'] > start]}
