from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cuegrid.image import api as image
from cuegrid.plan import api as plan
from cuegrid.probes import cg1
from cuegrid.reader import api as reader
from cuegrid.rig import api as rig
from cuegrid.wire import api as wire


class TestStrip(TestCase):
    def setUp(self):
        tape = reader.read_tape('arrival', reader.Fragments((cg1('BFF'),)))
        survey = rig.Cabinet.parse({'cabinet': 'table', 'revision': 1, 'available': ['F']})
        request = plan.Request.parse({'scene': 'arrival', 'cabinet': 'table', 'rail': 'F'}, 'manual')
        self.draft = plan.prepare('first', request, tape, survey)
        self.strip = image.render(self.draft)
        self.mount = image.Mounted.build(self.draft, self.strip)

    def test_exact_binary_strip_in_normal_path(self):
        self.assertEqual(self.strip.raw(), b'P5\n3 1\n255\n\x40\x80\x80')
        self.assertEqual(image.Strip.read(self.strip.raw()), self.strip)
        self.assertEqual(image.inspect(self.mount, 1)['level'], 128)
        self.assertEqual(self.strip.histogram(), {'64': 1, '128': 2, '255': 0, '0': 0})

    def test_pgm_header_and_levels_enforced(self):
        for raw in (b'P5\n2 1\n255\n\0', b'P5\n1 2\n255\n\0', b'P5\n1 1\n255\n\x01', b'P5\n1'):
            with self.subTest(raw=raw), self.assertRaises(wire.Invalid):
                image.Strip.read(raw)
        with self.assertRaises(wire.Invalid):
            image.Strip(b'')
        with self.assertRaises(wire.Invalid):
            self.strip.pixel(-1)

    def test_output_receipt_requires_origin_and_digest(self):
        data = self.mount.record()
        received = image.Mounted.parse(data)
        received.reconcile(self.draft)
        self.assertEqual(received.strip.fingerprint, self.strip.fingerprint)
        data['image_sha256'] = '0' * 64
        with self.assertRaises(wire.Invalid):
            image.Mounted.parse(data)
        wrong = image.Mounted.build(self.draft, image.Strip(bytes((64, 128, 64))))
        with self.assertRaises(wire.Conflict):
            wrong.reconcile(self.draft)

    def test_readout_keeps_dark_columns_inside_a_sample(self):
        strip = image.Strip(bytes((0, 128, 128, 0, 64)))
        mount = image.Mounted.build(self.draft, strip)
        report = image.readout(mount, 2, 5)
        self.assertEqual(report['levels'], [128, 0, 64])
        self.assertEqual(report['energized'], 2)
        self.assertEqual(report['runs'], [{'first': 1, 'end': 3, 'level': 128},
                                          {'first': 4, 'end': 5, 'level': 64}])
        with self.assertRaises(wire.Invalid):
            strip.columns(0, 6)

    def test_export_uses_frozen_bytes_and_exclusive_path(self):
        playback = image.playback(self.mount)
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'strip.pgm'
            exported = image.write_playback(playback, target)
            self.assertEqual(exported['width'], 3)
            self.assertEqual(target.read_bytes(), self.strip.raw())
            with self.assertRaises(FileExistsError):
                image.write_playback(playback, target)

    def test_compare_exposes_first_electrical_difference(self):
        same = self.strip.compare(self.strip)
        changed = self.strip.compare(image.Strip(bytes((64, 0, 128))))
        narrower = self.strip.compare(image.Strip(bytes((64, 128))))
        self.assertEqual(same, {'equal_width': True, 'first_mismatch': None})
        self.assertEqual(changed, {'equal_width': True, 'first_mismatch': 1})
        self.assertFalse(narrower['equal_width'])

    def test_declared_width_and_circuit_are_checked_on_readback(self):
        fields = self.mount.record()
        fields['width'] += 1
        with self.assertRaises(wire.Invalid):
            image.Mounted.parse(fields)
        fields = self.mount.record()
        fields['rail'] = 'S'
        with self.assertRaises(wire.Invalid):
            image.Mounted.parse(fields)
        with self.assertRaises(wire.Conflict):
            self.mount.verify(plan.Draft.parse({**self.draft.record(), 'draft': 'another'}))
