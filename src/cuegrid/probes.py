"""Routine delivery and on-demand bounded recording probes."""
from pathlib import Path
from random import Random
from statistics import quantiles
from tempfile import TemporaryDirectory
from time import perf_counter
from zlib import crc32
import tracemalloc

from cuegrid.desk import api as desk
from cuegrid.reader import api as reader
from cuegrid.score import api as score
from cuegrid.wire import api as wire


PACKED_CODE = {'B': '0', 'F': '10', 'S': '110', '-': '111'}


def cg1(codes):
    return b'CG1\n' + b'\n'.join(code.encode('ascii') for code in codes) + b'\n.\n'


def cg2(codes):
    bits = ''.join(PACKED_CODE[code if isinstance(code, str) else chr(code)] for code in codes)
    body = bits + '0' * ((8 - len(bits) % 8) % 8)
    payload = bytes(int(body[offset:offset + 8], 2) for offset in range(0, len(body), 8))
    head = b'CG2' + len(bits).to_bytes(2, 'big') + payload
    return head + crc32(head).to_bytes(4, 'big')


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
            pass
        else:
            raise AssertionError('a missing final newline was accepted')

        packed = cg2(codes)
        packed_cuts = [rng.randrange(0, 9) for _ in range(len(packed) // 3)]
        pieces = reader.Fragments.from_recording(packed, packed_cuts)
        packed_tape = reader.read_tape('fuzz', pieces)
        if [cue.code for cue in packed_tape.cues] != codes:
            raise AssertionError('packed cue order changed at a fragment boundary')
        if packed_tape.logical_id != tape.logical_id:
            raise AssertionError('CG1 and CG2 recordings of the same show diverged logically')
        # Every structural or sealing defect must be refused with no cue output.
        for broken in damaged_packets(rng, codes, packed):
            try:
                reader.read_tape('fuzz', reader.Fragments.from_recording(broken, packed_cuts))
            except wire.Invalid:
                continue
            raise AssertionError('a damaged CG2 recording was accepted')
    return {'rounds': rounds, 'seed': args.seed, 'valid': rounds * 2, 'rejected': rounds * 4}


def damaged_packets(rng, codes, packed):
    n = int.from_bytes(packed[3:5], 'big')
    payload_end = 5 + (n + 7) // 8
    truncation = packed[:rng.randrange(0, len(packed))]
    bad_crc = bytearray(packed)
    bad_crc[-1] ^= 0xFF
    if n % 8:
        # A CRC-valid recording whose declared padding carries a stray one.
        padded = bytearray(packed)
        padded[payload_end - 1] |= 1
        sealed = bytes(padded[:payload_end])
        structural = sealed + crc32(sealed).to_bytes(4, 'big')
    else:
        structural = packed + b'\x00'
    # CRC-valid recording whose payload now ends inside the final prefix code,
    # reproducing the supplied partial.cg2 failure mode.
    tail = len(PACKED_CODE[codes[-1]])
    smaller = max(1, n - (tail - 1) if tail > 1 else 1)
    shorter_payload = 5 + (smaller + 7) // 8
    shortened = packed[:3] + smaller.to_bytes(2, 'big') + packed[5:shorter_payload]
    shortened += crc32(shortened).to_bytes(4, 'big')
    return (truncation, bytes(bad_crc), structural, shortened)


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
