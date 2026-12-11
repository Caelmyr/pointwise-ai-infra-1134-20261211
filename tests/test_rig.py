from unittest import TestCase

from cuegrid.rig import api as rig
from cuegrid.wire import api as wire


def survey(revision, available, cabinet='table'):
    return rig.Cabinet.parse({'cabinet': cabinet, 'revision': revision, 'available': available})


class TestCabinet(TestCase):
    def test_physical_limit_and_common_channel(self):
        current = survey(1, ['S', 'F'])
        self.assertEqual(current.ready, ('F', 'S'))
        self.assertEqual(current.capacity()['auxiliary_sockets'], 1)
        for rail in current.ready:
            selector = rig.Selector(rail)
            self.assertEqual(selector.level('B'), 64)
            self.assertEqual(selector.level('-'), 0)
            self.assertEqual(len(selector.electrical_card()['blocked']), 1)
        self.assertEqual(rig.Selector('F').level('S'), 0)
        self.assertEqual(rig.Selector('S').level('F'), 0)

    def test_malformed_survey_does_not_define_outlets(self):
        for rails in ([], ['S', 'S'], ['-'], ['F', 'S', 'B']):
            with self.subTest(rails=rails), self.assertRaises(wire.Invalid):
                survey(1, rails)
        with self.assertRaises(wire.Invalid):
            survey(True, ['F'])

    def test_next_survey_and_exact_retry(self):
        prior = survey(2, ['F', 'S'])
        current = survey(3, ['F'])
        rig.validate_revision(prior, current)
        rig.validate_revision(current, current)
        for alternative in (survey(3, ['S']), survey(5, ['F']), survey(4, ['F'], 'annex')):
            with self.subTest(alternative=alternative), self.assertRaises(wire.Conflict):
                rig.validate_revision(current, alternative)

    def test_outage_is_an_actual_change_to_base_survival(self):
        first = survey(1, ['F', 'S'])
        current = first.without('S')
        self.assertEqual(current, survey(2, ['F']))
        self.assertEqual(current.default_rail, 'F')
        self.assertTrue(current.has('F'))
        self.assertFalse(current.outlet('S')['ready'])
        self.assertEqual(rig.revision_diff(first, current)['affected'], ['S'])
        with self.assertRaises(wire.Conflict):
            current.require('S')

    def test_binding_preserves_original_survey(self):
        first = survey(1, ['F', 'S'])
        changed = survey(2, ['F'])
        binding = rig.Binding.prepare(first, 'S')
        binding.verify_origin(first)
        self.assertEqual(binding.record()['survey_digest'], first.fingerprint)
        with self.assertRaises(wire.Conflict):
            binding.verify_origin(changed)
        review = binding.review(changed)
        self.assertEqual(review['revision'], 1)
        self.assertFalse(review['selected_ready'])

    def test_survey_history_preserves_disconnected_interval(self):
        readings = [survey(1, ['F', 'S']), survey(2, ['F']), survey(3, ['S'])]
        summary = rig.history_view('table', readings)
        self.assertEqual(summary['ready_intervals'], {'F': [[1, 3]], 'S': [[1, 2], [3, None]]})
        self.assertEqual(summary['changes'][1]['removed'], ['S'])
        self.assertEqual(summary['changes'][2]['newly_ready'], ['S'])
        with self.assertRaises(wire.Invalid):
            rig.history_view('annex', readings)

    def test_outlet_without_rejects_removing_the_only_ready_rail(self):
        only = survey(4, ['S'])
        with self.assertRaises(wire.Invalid):
            only.without('S')
        with self.assertRaises(wire.Conflict):
            only.without('F')
        older = survey(3, ['S'])
        with self.assertRaises(wire.Conflict):
            rig.check_handoff(only, older, 'S')
