"""Incremental reader for the packed CG2 controller format.

The reader accepts bytes one fragment at a time, so a code may arrive split
across any byte boundary. Every parsed cue keeps its evidence as a half-open
bit interval over the whole physical tape, where the first payload bit is
bit 40 (the five-byte header occupies bits 0..39).
"""
from zlib import crc32

from cuegrid.score import api as score
from cuegrid.wire import api as wire


MAGIC = b'CG2'
HEADER = 5
TRAILER = 4
MAX_BITS = 24576
# CG2 prefix codes: 0 -> B, 10 -> F, 110 -> S, 111 -> blank beat.
CODE_BOOK = {'0': 'B', '10': 'F', '110': 'S', '111': '-'}
PAYLOAD_FIRST_BIT = HEADER * 8


class PackedReader:
    def __init__(self):
        self.position = 0
        self.buffer = bytearray()
        self.significant = None
        self.items = []
        self.phase = 'header'      # header | payload | trailer
        self.bit_index = 0
        self.pending = ''

    def feed(self, chunk):
        if self.position + len(chunk) > wire.TAPE_LIMIT:
            raise wire.Invalid('tape exceeds the upload limit')
        for byte in chunk:
            self.consume(byte)
            self.position += 1

    def consume(self, byte):
        index = self.position
        if self.phase == 'header':
            if index < len(MAGIC):
                if byte != MAGIC[index]:
                    raise wire.Invalid(f'unknown tape marker at byte {index}')
            elif index == 3:
                self.significant = byte
            elif index == 4:
                self.significant = (self.significant << 8) | byte
                if not 1 <= self.significant <= MAX_BITS:
                    raise wire.Invalid('CG2 payload length must be between 1 and 24576 bits')
                self.phase = 'payload'
            self.buffer.append(byte)
            return
        if self.phase == 'payload':
            self.buffer.append(byte)
            payload_bits = (len(self.buffer) - HEADER) * 8
            last = min(8, self.significant - self.bit_index)
            for offset in range(max(0, last)):
                self.read_bit((byte >> (7 - offset)) & 1)
            if self.significant > payload_bits:
                return
            for offset in range(last, 8):
                if (byte >> (7 - offset)) & 1:
                    raise wire.Invalid('CG2 padding bits past the payload must be zero')
            self.phase = 'trailer'
            return
        # Trailer bytes: anything past the four CRC bytes is trailing junk.
        if len(self.buffer) - HEADER - self.payload_bytes() >= TRAILER:
            raise wire.Invalid(f'bytes follow the CG2 checksum at byte {index}')
        self.buffer.append(byte)

    def payload_bytes(self):
        return (self.significant + 7) // 8

    def read_bit(self, value):
        bit = PAYLOAD_FIRST_BIT + self.bit_index
        self.bit_index += 1
        self.pending += '1' if value else '0'
        code = CODE_BOOK.get(self.pending)
        if code is None:
            if len(self.pending) == 3:
                raise wire.Invalid(f'invalid CG2 code at bit {bit}')
            return
        if len(self.items) >= score.MAX_TICKS:
            raise wire.Invalid('tape has too many cues')
        width = len(self.pending)
        self.items.append(score.Cue(code, wire.BitSpan(bit - width + 1, bit + 1)))
        self.pending = ''

    def finish(self):
        if self.phase == 'header' or self.significant is None:
            raise wire.Invalid('tape ended inside the CG2 header')
        payload_bytes = self.payload_bytes()
        expected = HEADER + payload_bytes + TRAILER
        if self.position < expected:
            raise wire.Invalid('tape ended before the CG2 checksum')
        stored = int.from_bytes(self.buffer[HEADER + payload_bytes:expected], 'big')
        if crc32(bytes(self.buffer[:HEADER + payload_bytes])) != stored:
            raise wire.Invalid('CG2 checksum does not match the recording')
        if self.pending:
            raise wire.Invalid('CG2 payload stops in the middle of a code')
        if self.bit_index != self.significant:
            raise wire.Invalid('CG2 payload does not end on a code boundary')
        if not self.items:
            raise wire.Invalid('tape has no cues')
        return tuple(self.items)

    @property
    def waiting_for(self):
        if self.phase == 'header':
            return 'header'
        if self.phase == 'payload':
            return 'code' if not self.pending else 'code-bit'
        return 'checksum'


def audit_read(raw, tape):
    """Re-decode the archived recording and reconcile every physical receipt."""
    if tape.format != 'CG2':
        raise wire.Invalid('packed recording audit requires CG2')
    if len(raw) < HEADER + 1 + TRAILER or raw[:len(MAGIC)] != MAGIC:
        raise wire.Invalid('CG2 magic does not match its stored format')
    reader = PackedReader()
    reader.feed(raw)
    cues = reader.finish()
    if len(raw) != HEADER + reader.payload_bytes() + TRAILER:
        raise wire.Invalid('CG2 recording length disagrees with its header')
    if len(cues) != len(tape.cues):
        raise wire.Invalid('CG2 cue index disagrees with its packed recording')
    for tick, (parsed, event) in enumerate(zip(cues, tape.cues)):
        if parsed != event:
            raise wire.Invalid(f'CG2 receipt has the wrong position or symbol at tick {tick}')
        if event.evidence.bits(raw) not in CODE_BOOK or CODE_BOOK[event.evidence.bits(raw)] != event.code:
            raise wire.Invalid(f'CG2 receipt has the wrong symbol at tick {tick}')
    return len(cues)
