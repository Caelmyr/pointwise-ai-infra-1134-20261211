from dataclasses import replace
from unittest import TestCase

from cuegrid.plan import api as plan
from cuegrid.probes import cg1
from cuegrid.reader import api as reader
from cuegrid.rig import api as rig
from cuegrid.wire import api as wire


class TestPlan(TestCase):
    def setUp(self):
        self.tape = reader.read_tape('finale', reader.Fragments((cg1('BFSF-SSF'),)))
        self.survey = rig.Cabinet.parse({'cabinet': 'table', 'revision': 1, 'available': ['F', 'S']})
        self.form = {'scene': 'finale', 'cabinet': 'table'}

    def make(self, rail='S'):
        request = plan.Request.parse({**self.form, 'rail': rail}, 'manual')
        return plan.prepare('take', request, self.tape, self.survey)

    def test_manual_options_have_distinct_positions(self):
        focused, diffuse = self.make('S'), self.make('F')
        self.assertEqual([mark.tick for mark in focused.marks], [0, 2, 5, 6])
        self.assertEqual([mark.tick for mark in diffuse.marks], [0, 1, 3, 7])
        self.assertEqual(focused.ticks, 8)
        self.assertEqual(diffuse.ticks, 8)
        self.assertNotEqual(focused.fingerprint, diffuse.fingerprint)

    def test_invalid_manual_preparation_on_unavailable_rail(self):
        request = plan.Request.parse({**self.form, 'rail': 'S'}, 'manual')
        with self.assertRaises(wire.Conflict):
            plan.prepare('take', request, self.tape, self.survey.without('S'))
        with self.assertRaises(wire.Invalid):
            plan.Request.parse({**self.form, 'rail': 'S'}, 'auto')

    def test_auto_handles_tape_missing_optional_cues(self):
        request = plan.Request.parse(self.form, 'auto')
        tape = reader.read_tape('finale', reader.Fragments((cg1('BB'),)))
        draft = plan.prepare('plain', request, tape, self.survey)
        self.assertTrue(request.matches(draft))
        self.assertIn(draft.rail, self.survey.ready)
        self.assertEqual([mark.level for mark in draft.marks], [64, 64])
        self.assertEqual(plan.report(draft, tape)['summary']['unwired'], 0)

    def test_draft_authenticates_marks_against_archive(self):
        draft = self.make()
        recovered = plan.Draft.parse(draft.record())
        plan.verify(recovered, self.tape)
        with self.assertRaises(wire.Conflict):
            plan.verify(replace(draft, marks=draft.marks[1:]), self.tape)
        with self.assertRaises(wire.Conflict):
            plan.verify(replace(draft, raw_id='0' * 64), self.tape)
        doc = draft.record()
        doc['marks'].append(doc['marks'][0])
        with self.assertRaises(wire.Invalid):
            plan.Draft.parse(doc)

    def test_counts_keep_blank_separate_from_unwired_rail(self):
        draft = self.make()
        report = plan.report(draft, self.tape)
        self.assertEqual(report['summary'], {'common': 1, 'auxiliary': 3, 'blank': 1, 'unwired': 3})
        self.assertEqual(report['dark'][2], {'tick': 4, 'code': '-', 'cause': 'blank'})
        self.assertEqual(report['socket_summary']['most_optional_ticks'], 3)
        self.assertEqual([item['unwired'] for item in report['alternatives']], [3, 3])

    def test_trace_exposes_source_even_for_dark_tick(self):
        draft = self.make()
        self.assertEqual(plan.trace(draft, self.tape, 2)['level'], 255)
        dark = plan.trace(draft, self.tape, 3)
        self.assertEqual(dark['code'], 'F')
        self.assertEqual(dark['level'], 0)
        self.assertEqual(dark['raw_hex'], '46')
        self.assertEqual(dark['bits'], [80, 88])

    def test_cabinet_mismatch_fails_before_creating_draft(self):
        request = plan.Request.parse({**self.form, 'cabinet': 'annex', 'rail': 'F'}, 'manual')
        with self.assertRaises(wire.Conflict):
            plan.prepare('wrong-cabinet', request, self.tape, self.survey)
        initial = self.make('F')
        self.assertFalse(request.matches(initial))
        exact = plan.Request.parse({**self.form, 'rail': 'F'}, 'manual')
        self.assertTrue(exact.matches(initial))
        self.assertFalse(exact.matches(self.make('S')))
