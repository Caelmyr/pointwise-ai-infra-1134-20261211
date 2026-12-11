from unittest import TestCase
from zlib import crc32

from cuegrid.probes import cg2
from cuegrid.reader import api as reader
from cuegrid.reader.packed import PackedReader, audit_read
from cuegrid.score import api as score
from cuegrid.wire import api as wire


FINALE = b'BFSF-SSF'


def pack(bits, n=None):
    n = len(bits) if n is None else n
    body = bits + '0' * (-len(bits) % 8)
    payload = bytes(int(body[offset:offset + 8], 2) for offset in range(0, len(body), 8))
    head = b'CG2' + n.to_bytes(2, 'big') + payload
    return head + crc32(head).to_bytes(4, 'big')


class TestPackedReader(TestCase):
    def test_decodes_supplied_finale_and_matches_cg1_logic(self):
        tape = reader.read_tape('finale', reader.Fragments((cg2(FINALE),)))
        self.assertEqual(tape.format, 'CG2')
        self.assertEqual([cue.code for cue in tape.cues], list(FINALE.decode()))
        legacy = reader.read_tape('finale', reader.Fragments((
            b'CG1\n' + b'\n'.join(bytes([c]) for c in FINALE) + b'\n.\n',)))
        self.assertEqual(tape.logical_id, legacy.logical_id)
        self.assertNotEqual(tape.raw_id, legacy.raw_id)

    def test_evidence_uses_whole_tape_bit_addresses_from_bit_40(self):
        tape = reader.read_tape('finale', reader.Fragments((cg2(FINALE),)))
        self.assertEqual(tape.cues[0].evidence.view(), [40, 41])
        self.assertEqual([cue.evidence.width for cue in tape.cues], [1, 2, 3, 2, 3, 3, 3, 2])
        # The F at tick 1 crosses the first physical payload byte boundary.
        card = tape.lookup(1)
        self.assertEqual(card['bits'], [41, 43])
        self.assertEqual(card['cover_bytes'], [5, 6])
        self.assertEqual(card['raw_bits'], '10')
        self.assertEqual(tape.tick_at(42)['tick'], 1)

    def test_same_tape_identical_at_every_cut_with_empty_fragments(self):
        raw = cg2(FINALE)
        reference = reader.read_tape('show', reader.Fragments((raw,)))
        for cut in range(len(raw) + 1):
            with self.subTest(cut=cut):
                tape = reader.read_tape('show', reader.Fragments((raw[:cut], b'', raw[cut:])))
                self.assertEqual(tape, reference)
        bytewise = reader.Fragments(tuple(bytes([byte]) for byte in raw))
        self.assertEqual(reader.read_tape('show', bytewise), reference)

    def test_partial_recording_with_valid_crc_is_refused(self):
        # payload n=3 leaves the prefix "11" without a completed code.
        partial = pack('011', n=3)
        with self.assertRaises(wire.Invalid):
            reader.read_tape('show', reader.Fragments((partial,)))
        for cut in range(len(partial)):
            with self.subTest(cut=cut), self.assertRaises(wire.Invalid):
                reader.read_tape('show', reader.Fragments((partial[:cut],)))

    def test_structure_padding_and_checksum_failures_leave_nothing(self):
        good = cg2(FINALE)
        bad_crc = bytearray(good)
        bad_crc[-1] ^= 0x01
        cases = {
            'magic': b'XX2' + good[3:],
            'zero length': b'CG2\x00\x00' + good[5:],
            'length too large': b'CG2' + (24577).to_bytes(2, 'big') + good[5:],
            'bad checksum': bytes(bad_crc),
            'trailing byte': good + b'\x00',
            'padding one': pack('0' * 8 + '1', n=9),
        }
        for label, raw in cases.items():
            with self.subTest(label=label), self.assertRaises(wire.Invalid):
                reader.read_tape('show', reader.Fragments((raw,)))

    def test_padding_bit_must_be_zero_even_with_valid_crc(self):
        sealed = bytearray(pack('000000000', n=9))
        sealed[6] |= 0x01
        payload_end = 5 + 2
        sealed[payload_end:payload_end + 4] = crc32(bytes(sealed[:payload_end])).to_bytes(4, 'big')
        with self.assertRaises(wire.Invalid):
            reader.read_tape('show', reader.Fragments((bytes(sealed),)))

    def test_tick_limit_and_incremental_feed(self):
        largest = pack('0' * score.MAX_TICKS)
        decoder = PackedReader()
        for index in range(0, len(largest), 3):
            decoder.feed(largest[index:index + 3])
        self.assertEqual(len(decoder.finish()), score.MAX_TICKS)
        with self.assertRaises(wire.Invalid):
            reader.read_tape('show', reader.Fragments((pack('0' * (score.MAX_TICKS + 1)),)))

    def test_audit_rejects_shifted_cg2_receipt(self):
        tape = reader.read_tape('show', reader.Fragments((cg2(FINALE),)))
        clean = tape.save()
        shifted = dict(clean, cues=[dict(clean['cues'][0], bits=[40, 43]), *clean['cues'][1:]])
        with self.assertRaises(wire.Invalid):
            audit_read(tape.raw, score.Tape.parse(shifted))

    def test_upload_limit_still_applies_to_packed_tape(self):
        oversized = bytes(wire.TAPE_LIMIT + 1)
        with self.assertRaises(wire.Invalid):
            reader.Fragments.from_recording(oversized, [4])
