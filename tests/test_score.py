from unittest import TestCase
from zlib import crc32

from cuegrid.reader import api as reader
from cuegrid.score import api as score
from cuegrid.wire import api as wire


RAW = b'CG1\nB\nF\n-\nS\n.\n'


class TestTape(TestCase):
    def setUp(self):
        self.tape = reader.read_tape('evening', reader.Fragments((RAW,)))

    def test_round_trip_preserves_raw_and_logical_identity(self):
        result = score.Tape.parse(self.tape.save())
        self.assertEqual(result.raw, RAW)
        self.assertEqual(result.cues, self.tape.cues)
        self.assertEqual(result.logical_id, self.tape.logical_id)
        result.verify_origin(self.tape.raw_id)
        with self.assertRaises(wire.Conflict):
            result.verify_origin('0' * 64)

    def test_lookup_keeps_original_coordinates(self):
        view = self.tape.lookup(1)
        self.assertEqual(view['bits'], [48, 56])
        self.assertEqual(view['raw_hex'], '46')
        self.assertEqual(view['raw_bits'], '01000110')
        self.assertEqual(view['cover_bytes'], [6, 7])
        self.assertEqual(self.tape.tick_at(55), view)
        self.assertIsNone(self.tape.tick_at(56)['tick'])
        self.assertIsNone(self.tape.tick_at(0)['tick'])

    def test_tick_window_retains_real_positions(self):
        window = self.tape.summarize(1, 3)
        self.assertEqual(window['window'], [1, 3])
        self.assertEqual(window['counts'], {'B': 0, 'F': 1, 'S': 0, '-': 1})
        self.assertEqual([row['tick'] for row in window['cues']], [1, 2])
        for bounds in ((-1, 2), (1, 1), (2, 5)):
            with self.subTest(bounds=bounds), self.assertRaises(wire.Invalid):
                self.tape.summarize(*bounds)

    def test_bit_windows_keep_archive_identity(self):
        first = self.tape.raw_window(0, 4)
        self.assertEqual(wire.from_base64(first['payload'], 4, 'source'), b'CG1\n')
        self.assertEqual(first['raw_id'], self.tape.raw_id)
        self.assertEqual(first['slice_digest'], wire.digest(b'CG1\n'))
        with self.assertRaises(wire.Invalid):
            self.tape.raw_window(0, len(RAW) + 1)

    def test_ordered_evidence_rejects_overlaps(self):
        data = self.tape.save()
        data['cues'][1]['bits'] = [39, 50]
        with self.assertRaises(wire.Invalid):
            score.Tape.parse(data)
        data = self.tape.save()
        data['cues'][-1]['bits'] = [100, 999]
        with self.assertRaises(wire.Invalid):
            score.Tape.parse(data)

    def test_compare_missing_tail_without_reordering(self):
        other = reader.read_tape('edited', reader.Fragments((b'CG1\nB\nS\n.\n',)))
        result = score.compare(self.tape, other)
        self.assertEqual(result['different'], [{'tick': 1, 'reference': 'F', 'candidate': 'S'},
                                               {'tick': 2, 'reference': '-', 'candidate': None},
                                               {'tick': 3, 'reference': 'S', 'candidate': None}])
        self.assertFalse(result['same_timing'])
        self.assertTrue(score.compare(self.tape, self.tape)['same_recording'])

    def test_timeline_reports_real_bit_coverage(self):
        timeline = score.row_export(self.tape)
        self.assertEqual(timeline['evidence_widths'], {'8': 4})
        self.assertEqual(timeline['coverage']['addressed_bits'], 32)
        self.assertEqual(timeline['coverage']['unaddressed_bits'], len(RAW) * 8 - 32)
        self.assertEqual(score.cue_times(self.tape, 'S'), [3])

    def test_logical_identity_ignores_different_physical_layout(self):
        logical = tuple(event.code for event in self.tape.cues)
        widths = {'B': 1, 'F': 2, 'S': 3, '-': 3}
        offset, cues = 40, []
        for code in logical:
            end = offset + widths[code]
            cues.append(score.Cue(code, wire.BitSpan(offset, end)))
            offset = end
        packet = bytes.fromhex('43473200095f00')
        verify = crc32(packet).to_bytes(4, 'big')
        packed = score.Tape('packed', 'CG2', tuple(cues), packet + verify)
        self.assertEqual([packed.lookup(i)['raw_bits'] for i in range(4)], ['0', '10', '111', '110'])
        compare = score.compare(self.tape, packed)
        self.assertTrue(compare['same_timing'])
        self.assertFalse(compare['same_recording'])
        self.assertEqual(packed.logical_id, self.tape.logical_id)
