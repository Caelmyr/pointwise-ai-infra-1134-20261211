from unittest import TestCase

from cuegrid.reader import api as reader
from cuegrid.reader.lines import audit_read
from cuegrid.score import api as score
from cuegrid.wire import api as wire


TAPE = b'CG1\nB\nF\nS\n-\n.\n'


class TestReader(TestCase):
    def test_same_result_at_every_split(self):
        original = reader.read_tape('show', reader.Fragments((TAPE,)))
        for cut in range(len(TAPE) + 1):
            with self.subTest(cut=cut):
                chunks = reader.Fragments((TAPE[:cut], b'', TAPE[cut:]))
                self.assertEqual(reader.read_tape('show', chunks), original)
        as_bytes = reader.Fragments(tuple(bytes([byte]) for byte in TAPE))
        self.assertEqual(reader.read_tape('show', as_bytes), original)

    def test_masked_transport_does_not_cross_uploads(self):
        first, other = reader.LineReader(), reader.LineReader()
        first.feed(b'CG1\nB')
        other.feed(b'CG1\nF\n.\n')
        first.feed(b'\n.\n')
        self.assertEqual(first.finish()[0].code, 'B')
        self.assertEqual(other.finish()[0].code, 'F')

    def test_waiting_state_on_line_boundary(self):
        decoder = reader.LineReader()
        for fragment, expected in [(b'C', 'header'), (b'G1\n', 'cue'), (b'B', 'linefeed'),
                                   (b'\n', 'cue'), (b'.', 'linefeed'), (b'\n', 'sealed')]:
            decoder.feed(fragment)
            self.assertEqual(decoder.waiting_for, expected)
        self.assertEqual(decoder.finish()[0].evidence.view(), [32, 40])

    def test_rejects_every_truncation_of_valid_tape(self):
        for cut in range(len(TAPE)):
            with self.subTest(cut=cut), self.assertRaises(wire.Invalid):
                reader.read_tape('show', reader.Fragments((TAPE[:cut],)))

    def test_terminal_padding_is_not_an_extra_record(self):
        for append in (b'\0', b'\n', b'B\n', b'.\n'):
            with self.subTest(append=append), self.assertRaises(wire.Invalid):
                reader.read_tape('show', reader.Fragments((TAPE, append)))
        with self.assertRaises(wire.Invalid):
            reader.read_tape('show', reader.Fragments((b'CG1\n.\n',)))

    def test_fragment_profile_uses_actual_byte_counts(self):
        request = reader.load_body('show', TAPE, (0, 1, 4))
        scene, pieces = reader.record_request(request)
        self.assertEqual(list(pieces.byte_offsets()), [(0, 0), (0, 1), (1, 5), (5, len(TAPE))])
        tape = reader.read_tape(scene, pieces)
        profile = reader.signed_profile(pieces, tape)
        self.assertEqual(profile['first_split'], 1)
        self.assertEqual(profile['empty_fragments'], 1)
        self.assertEqual(profile['initial_hex'], '4347310a')
        self.assertEqual(pieces.raw(), TAPE)

    def test_audit_rejects_a_shifted_source_receipt(self):
        clean = reader.read_tape('show', reader.Fragments((TAPE,)))
        item = clean.save()
        item['cues'][0]['bits'] = [31, 39]
        shifted = score.Tape.parse(item)
        with self.assertRaises(wire.Invalid):
            audit_read(TAPE, shifted)

    def test_ingress_limits_apply_to_decoded_total(self):
        first = wire.to_base64(b'B' * wire.TAPE_LIMIT)
        second = wire.to_base64(b'F')
        self.assertEqual(reader.Fragments.from_documents([first, '']).profile()['total_bytes'], wire.TAPE_LIMIT)
        with self.assertRaises(wire.Invalid):
            reader.Fragments.from_documents([first, second])
        with self.assertRaises(wire.Invalid):
            reader.Fragments.from_recording(bytes(wire.TAPE_LIMIT + 1), [4])
        with self.assertRaises(wire.Invalid):
            reader.chunk_widths('byte,4')
