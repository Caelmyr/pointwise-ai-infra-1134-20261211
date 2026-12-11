from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cuegrid.plan import api as plan
from cuegrid.probes import cg1
from cuegrid.reader import api as reader
from cuegrid.rig import api as rig
from cuegrid.vault import api as vault
from cuegrid.wire import api as wire


class TestCabinetStore(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'shop.sqlite3'
        self.vault = vault.Vault(self.path)
        self.tape = reader.read_tape('arrival', reader.Fragments((cg1('BFF'),)))
        self.survey = rig.Cabinet.parse({'cabinet': 'table', 'revision': 1, 'available': ['F', 'S']})

    def test_round_trip_archive_and_exact_retry(self):
        with self.vault.transaction(change=True) as rows:
            self.assertTrue(rows.save_tape(self.tape))
            self.assertFalse(rows.save_tape(self.tape))
        with vault.Vault(self.path).transaction() as rows:
            self.assertEqual(rows.tape('arrival'), self.tape)
        self.assertEqual(self.vault.capabilities()['archives']['tape'], 1)

    def test_same_name_with_different_origin_is_a_conflict(self):
        with self.vault.transaction(change=True) as rows:
            rows.save_tape(self.tape)
        other = reader.read_tape('arrival', reader.Fragments((cg1('FBB'),)))
        with self.assertRaises(wire.Conflict), self.vault.transaction(change=True) as rows:
            rows.save_tape(other)
        with self.vault.transaction() as rows:
            self.assertEqual(rows.tape('arrival').raw_id, self.tape.raw_id)

    def test_transaction_rolls_back_incomplete_operation(self):
        with self.assertRaises(RuntimeError), self.vault.transaction(change=True) as rows:
            rows.save_tape(self.tape)
            rows.save_survey(self.survey)
            raise RuntimeError('operator disconnected')
        self.assertEqual(self.vault.capabilities()['archives'], dict.fromkeys(('tape', 'survey', 'draft', 'mount'), 0))

    def test_survey_keeps_original_revision_after_reopen(self):
        updated = self.survey.without('S')
        with self.vault.transaction(change=True) as rows:
            self.assertTrue(rows.save_survey(self.survey))
            self.assertTrue(rows.save_survey(updated))
            self.assertFalse(rows.save_survey(updated))
        with vault.Vault(self.path).transaction() as rows:
            self.assertEqual(rows.origin('table', 1), self.survey)
            self.assertEqual(rows.cabinet('table'), updated)
            self.assertEqual(rows.survey_history('table'), [self.survey, updated])

    def test_draft_origin_lookup_uses_archived_revision(self):
        request = plan.Request.parse({'scene': 'arrival', 'cabinet': 'table', 'rail': 'F'}, 'manual')
        draft = plan.prepare('trial', request, self.tape, self.survey)
        updated = self.survey.without('S')
        with self.vault.transaction(change=True) as rows:
            rows.save_tape(self.tape)
            rows.save_survey(self.survey)
            rows.save_draft(draft)
            rows.save_survey(updated)
        self.assertEqual(self.vault.draft_record('trial'), (draft, self.tape, updated))
        with self.vault.transaction() as rows:
            self.assertEqual(rows.scene_chain('arrival'), [{'draft': 'trial', 'revision': 1, 'rail': 'F', 'delivered': False}])

    def test_missing_receipts_are_distinct_from_empty_inventories(self):
        with self.vault.transaction(change=True) as rows:
            rows.save_tape(self.tape)
        with self.vault.transaction() as rows:
            self.assertEqual(rows.scene_mounts('arrival'), [])
            with self.assertRaises(wire.Missing):
                rows.mount('unissued')
            with self.assertRaises(wire.Missing):
                rows.tape('different')

    def test_missing_draft_cannot_bypass_delivery_origin(self):
        with self.vault.transaction(change=True) as rows:
            rows.save_tape(self.tape)
            rows.save_survey(self.survey)
        with self.assertRaises(wire.Missing):
            self.vault.delivery_record('unissued')
        with self.assertRaises(wire.Missing):
            self.vault.draft_record('unprepared')
        self.assertEqual(self.vault.capabilities()['archives'], {'tape': 1, 'survey': 1, 'draft': 0, 'mount': 0})
