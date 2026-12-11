"""Routine delivery and on-demand bounded recording probes."""
from pathlib import Path
from random import Random
from statistics import quantiles
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from cuegrid.desk import api as desk
from cuegrid.reader import api as reader
from cuegrid.score import api as score
from cuegrid.wire import api as wire


def cg1(codes):
    return b'CG1\n' + b'\n'.join(code.encode('ascii') for code in codes) + b'\n.\n'


def demo(args):
    with TemporaryDirectory(prefix='cuegrid-demo-') as temp:
        station = desk.Workstation(Path(temp) / 'shop.sqlite3')
        raw = cg1('BFFB')
        tape = reader.Fragments.from_recording(raw, (1, 0, 3, 2))
        scene = desk.dispatch(station, 'load', body={'scene': 'arrival', 'chunks': tape.documents()})
        survey = desk.dispatch(station, 'survey', body={'cabinet': 'table', 'revision': 1, 'available': ['F']})
        draft = desk.dispatch(station, 'prepare', 'arrival-shot',
                              {'scene': 'arrival', 'cabinet': 'table', 'rail': 'F'})
        mount = desk.dispatch(station, 'mount', 'arrival-shot', {})
        play = desk.dispatch(desk.Workstation(station.vault.path), 'play', 'arrival-shot')
        result = {'scene': scene, 'survey': survey, 'draft': draft, 'mount': mount, 'playback': play}
        result['routine'] = validate_routine(result)
        return result


def bench(args):
    ticks = wire.bound(args.ticks, 1, score.MAX_TICKS, 'ticks')
    rounds = wire.bound(args.rounds, 2, 100, 'rounds')
    raw = cg1(('BFS-' * ((ticks + 3) // 4))[:ticks])
    fragments = reader.Fragments.from_recording(raw, [31] * (len(raw) // 31))
    elapsed = []
    tracemalloc.start()
    try:
        for _ in range(rounds):
            start = perf_counter()
            reader.read_tape('bench', fragments)
            elapsed.append(perf_counter() - start)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {'ticks': ticks, 'rounds': rounds, 'bytes_per_second': round(len(raw) * rounds / sum(elapsed)),
            'p95_ms': round(quantiles(elapsed, n=100, method='inclusive')[94] * 1000, 3), 'peak_bytes': peak}


def fuzz(args):
    rng = Random(args.seed)
    rounds = wire.bound(args.rounds, 1, 2000, 'rounds')
    for _ in range(rounds):
        codes = rng.choices(score.CODES, k=rng.randint(1, 48))
        raw = cg1(codes)
        cuts = [rng.randrange(0, 18) for _ in range(len(raw) // 8)]
        tape = reader.read_tape('fuzz', reader.Fragments.from_recording(raw, cuts))
        if [cue.code for cue in tape.cues] != codes:
            raise AssertionError('cue order changed at a fragment boundary')
        try:
            reader.read_tape('fuzz', reader.Fragments.from_recording(raw[:-1], cuts))
        except wire.Invalid:
            continue
        raise AssertionError('a missing final newline was accepted')
    return {'rounds': rounds, 'seed': args.seed, 'valid': rounds, 'rejected': rounds}


def validate_routine(result):
    scene = result['scene']
    mount = result['mount']
    playback = result['playback']
    if mount['draft'] != playback['draft'] or mount['image_sha256'] != playback['image_sha256']:
        raise wire.Conflict('routine handoff did not survive reopening the cabinet database')
    if playback['width'] != scene['ticks']:
        raise wire.Conflict('routine strip disagrees with the scene length')
    raw = wire.sealed_bytes(playback, 'pgm', 'image_sha256', 64)
    header, pixels = raw.rsplit(b'\n', 1)
    if header != b'P5\n4 1\n255' or pixels != bytes((64, 128, 128, 64)):
        raise wire.Conflict('routine strip violates the known base and diffuse levels')
    return {'width': len(pixels), 'levels': list(pixels), 'archive_reopened': True}
