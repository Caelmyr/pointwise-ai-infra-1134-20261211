"""Decode a piece of recorded programme from actual byte fragments."""
from cuegrid.score import api as score
from cuegrid.wire import api as wire

from .fragment import Fragments
from .lines import LineReader, audit_read as audit_cg1
from .packed import MAGIC as CG2_MAGIC, PackedReader, audit_read as audit_cg2


def read_tape(scene, fragments):
    wire.name(scene, 'scene')
    raw = fragments.raw()
    if raw.startswith(CG2_MAGIC):
        decoder, tape_format, audit = PackedReader(), 'CG2', audit_cg2
    else:
        decoder, tape_format, audit = LineReader(), 'CG1', audit_cg1
    for chunk in fragments.chunks:
        decoder.feed(chunk)
    cues = decoder.finish()
    tape = score.Tape(scene, tape_format, cues, raw)
    audit(raw, tape)
    return tape


def record_request(body):
    fields = wire.require(body, ('scene', 'chunks'), 'load request')
    return wire.name(fields['scene'], 'scene'), Fragments.from_documents(fields['chunks'])


def chunk_widths(word):
    if word == 'byte':
        return word
    parts = word.split(',')
    if len(parts) > 256 or any(not part.isascii() or not part.isdigit() or len(part) > 6 for part in parts):
        raise wire.Invalid('chunk sizes must be decimal integers or byte')
    return tuple(int(value) for value in parts)


def load_body(scene, raw, cuts):
    widths = (1 for _ in raw) if cuts == 'byte' else cuts
    fragments = Fragments.from_recording(raw, widths)
    return {'scene': wire.name(scene, 'scene'), 'chunks': fragments.documents()}


def signed_profile(fragments, tape):
    summary = fragments.profile()
    if summary['total_bytes'] != len(tape.raw):
        raise wire.Conflict('archived tape length and upload length differ')
    return {**summary, 'initial_hex': fragments.prefix(4).hex(), 'received_sha256': tape.raw_id}
