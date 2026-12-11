from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cuegrid.wire import api as wire


class TestWire(TestCase):
    def test_number_boundaries(self):
        self.assertEqual(wire.bound(0, 0, 1, 'tick'), 0)
        self.assertEqual(wire.bound(1, 0, 1, 'tick'), 1)
        for invalid in (-1, 2, True, 0.0, '1'):
            with self.subTest(invalid=invalid), self.assertRaises(wire.Invalid):
                wire.bound(invalid, 0, 1, 'tick')

    def test_names_and_document_shapes(self):
        self.assertEqual(wire.name('lamp_2', 'cabinet'), 'lamp_2')
        for value in ('F', '', '..', 'a/', 'à', 'a' * 49):
            with self.subTest(value=value), self.assertRaises(wire.Invalid):
                wire.name(value, 'cabinet')
        self.assertEqual(wire.one_of({'tick': 2}, (('tick',), ('bit',)), 'source'), {'tick': 2})
        with self.assertRaises(wire.Invalid):
            wire.require({'rail': 'S'}, (), 'mount')

    def test_json_document_rejects_duplicate_and_nonfinite_fields(self):
        for value in (b'', b'{"x": 1, "x": 2}', b'{"x": NaN}', b'\xff', b'{'):
            with self.subTest(value=value), self.assertRaises(wire.Invalid):
                wire.json_document(value)
        self.assertEqual(wire.json_document(b'{"level": 0}'), {'level': 0})

    def test_seal_checks_raw_bytes_and_capacity(self):
        tape = b'F\0S'
        receipt = {'payload': wire.to_base64(tape), 'digest': wire.digest(tape)}
        self.assertEqual(wire.sealed_bytes(receipt, 'payload', 'digest', 3), tape)
        with self.assertRaises(wire.Invalid):
            wire.sealed_bytes(receipt, 'payload', 'digest', 2)
        receipt['payload'] = wire.to_base64(b'B\0S')
        with self.assertRaises(wire.Invalid):
            wire.sealed_bytes(receipt, 'payload', 'digest', 3)
        with self.assertRaises(wire.Invalid):
            wire.from_base64('a!*=', 3, 'tape')

    def test_address_cut_covers_both_bytes(self):
        payload = bytes.fromhex('ab80')
        span = wire.BitSpan.parse([7, 9])
        self.assertEqual(span.width, 2)
        self.assertEqual(span.byte_cover(), (0, 2))
        self.assertEqual(span.fragment(payload), payload)
        self.assertEqual(span.bits(payload), '11')
        self.assertTrue(span.includes(8))
        self.assertFalse(span.includes(9))
        self.assertFalse(span.intersects(wire.BitSpan(9, 10)))
        with self.assertRaises(wire.Invalid):
            span.bits(payload[:1])

    def test_reads_stop_at_size_limit(self):
        with TemporaryDirectory() as directory:
            route = Path(directory) / 'request.json'
            route.write_bytes(b'{"x":1}')
            self.assertEqual(wire.document_at(route), {'x': 1})
            with self.assertRaises(wire.Invalid):
                wire.read_file(route, 6)

    def test_cut_layout_preserves_empty_chunks_and_tail(self):
        self.assertEqual(list(wire.capped_chunks(b'CG1', [0, 1, 9], 9, 4)), [b'', b'C', b'G1', b''])
        for widths in ([1, 1, 1], [-1], [False]):
            with self.assertRaises(wire.Invalid):
                list(wire.capped_chunks(b'CG1', widths, 9, 3))

    def test_document_identity_respects_only_key_order(self):
        first = {'cabinet': 'table', 'revision': 1, 'available': ['F', 'S']}
        reordered = {'available': ['F', 'S'], 'cabinet': 'table', 'revision': 1}
        changed = {'available': ['S', 'F'], 'cabinet': 'table', 'revision': 1}
        self.assertEqual(wire.identity(first), wire.identity(reordered))
        self.assertNotEqual(wire.identity(first), wire.identity(changed))
        self.assertEqual(wire.fingerprint(wire.identity(first), 'survey'), wire.identity(first))
        for invalid in ('x' * 64, 'F' * 64, 'f' * 63):
            with self.subTest(invalid=invalid), self.assertRaises(wire.Invalid):
                wire.fingerprint(invalid, 'survey')
