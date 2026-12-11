from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cuegrid.desk import api as desk
from cuegrid.image import api as image
from cuegrid.plan import api as plan
from cuegrid.probes import cg1, cg2
from cuegrid.reader import api as reader
from cuegrid.rig import api as rig
from cuegrid.wire import api as wire


FINALE = 'BFSF-SSF'


class TestProjectionWidth(TestCase):
    def setUp(self):
        self.tape = reader.read_tape('finale', reader.Fragments((cg2(FINALE),)))
        self.survey = rig.Cabinet.parse({'cabinet': 'table', 'revision': 1, 'available': ['F', 'S']})

    def draft(self, rail):
        request = plan.Request.parse({'scene': 'finale', 'cabinet': 'table', 'rail': rail}, 'manual')
        return plan.prepare('take-' + rail, request, self.tape, self.survey)

    def test_strip_has_one_column_per_tick_including_dark(self):
        strip = image.render(self.draft('S'))
        self.assertEqual(strip.raw(), b'P5\n8 1\n255\n' + bytes((64, 0, 255, 0, 0, 255, 255, 0)))
        diffuse = image.render(self.draft('F'))
        self.assertEqual(diffuse.pixels, bytes((64, 128, 0, 128, 0, 0, 0, 128)))

    def test_same_programme_projects_identically_from_cg1_and_cg2(self):
        legacy = reader.read_tape('finale', reader.Fragments((cg1(FINALE),)))
        request = plan.Request.parse({'scene': 'finale', 'cabinet': 'table', 'rail': 'S'}, 'manual')
        legacy_draft = plan.prepare('legacy', request, legacy, self.survey)
        self.assertEqual(image.render(legacy_draft).raw(), image.render(self.draft('S')).raw())

    def test_reconcile_detects_a_dark_column_tamper(self):
        draft = self.draft('S')
        mounted = image.Mounted.build(draft, image.render(draft))
        tampered = image.Mounted.build(draft, image.Strip(b'\x00' + mounted.strip.pixels[1:]))
        with self.assertRaises(wire.Conflict):
            tampered.reconcile(draft)


class TestRailOutage(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'shop.sqlite3'
        self.station = desk.Workstation(self.db)
        tape = reader.load_body('finale', cg2(FINALE), 'byte')
        desk.dispatch(self.station, 'load', body=tape)
        desk.dispatch(self.station, 'survey',
                      body={'cabinet': 'table', 'revision': 1, 'available': ['F', 'S']})

    def send(self, verb, key=None, body=None):
        # Reopen the database on every call, mirroring a separate CLI process.
        return desk.dispatch(desk.Workstation(self.db), verb, key, body)

    def test_withdrawn_rail_cannot_be_first_mounted_but_history_survives(self):
        # First survey: prepare the S draft but do not mount it yet.
        spot = self.send('prepare', 'spot', {'scene': 'finale', 'cabinet': 'table', 'rail': 'S'})
        self.assertEqual(spot['rail'], 'S')
        self.send('survey', body={'cabinet': 'table', 'revision': 2, 'available': ['F']})

        # The first mount of the original S draft, from another process, fails.
        with self.assertRaises(wire.Conflict):
            self.send('mount', 'spot', {})
        self.assertEqual(self.send('health')['archives']['mount'], 0)

        # A previously issued strip (second scene) still reads back identically.
        historical = self._issued_history()
        replay = self.send('play', 'issued')
        self.assertEqual(replay['image_sha256'], historical['image_sha256'])
        retry = self.send('mount', 'issued', {})
        self.assertFalse(retry['created'])
        self.assertEqual(retry['image_sha256'], historical['image_sha256'])

        # A compliant replacement prepared from the same original tape mounts.
        self.send('prepare', 'diffuse', {'scene': 'finale', 'cabinet': 'table', 'rail': 'F'})
        replacement = self.send('mount', 'diffuse', {})
        self.assertTrue(replacement['created'])
        playback = self.send('play', 'diffuse')
        strip = image.Strip.read(wire.sealed_bytes(playback, 'pgm', 'image_sha256', 64))
        self.assertEqual(strip.pixels, bytes((64, 128, 0, 128, 0, 0, 0, 128)))

        # The blocked S draft and its source are retained for the investigation.
        chain = self.send('deliveries', 'finale')
        self.assertEqual([row['draft'] for row in chain['preparations']], ['diffuse', 'spot'])
        self.assertEqual([row['draft'] for row in chain['mounts']], ['diffuse'])
        self.assertFalse(chain['preparations'][1]['delivered'])

    def _issued_history(self):
        tape = reader.load_body('archive', cg1('BFS'), 'byte')
        desk.dispatch(desk.Workstation(self.db), 'load', body=tape)
        desk.dispatch(desk.Workstation(self.db), 'prepare', 'issued',
                      {'scene': 'archive', 'cabinet': 'table', 'rail': 'F'})
        # The F rail is still present at revision 2, so this delivery is valid.
        return desk.dispatch(desk.Workstation(self.db), 'mount', 'issued', {})

    def test_auto_prefers_the_rail_that_lights_more_real_beats(self):
        auto = self.send('auto', 'pick', {'scene': 'finale', 'cabinet': 'table'})
        self.assertEqual(auto['mode'], 'auto')
        self.assertEqual(auto['rail'], 'S')
        self.assertEqual(auto['summary'], {'common': 1, 'auxiliary': 3, 'blank': 1, 'unwired': 3})
        self.send('survey', body={'cabinet': 'table', 'revision': 2, 'available': ['F']})
        fallback = self.send('auto', 'pick-f', {'scene': 'finale', 'cabinet': 'table'})
        self.assertEqual(fallback['rail'], 'F')
