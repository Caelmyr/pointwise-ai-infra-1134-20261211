"""Serialize mutations while holding each read view on one database snapshot."""
from contextlib import contextmanager
from pathlib import Path
from sqlite3 import OperationalError

from cuegrid.wire import api as wire

from .records import Records
from .schema import open_store


class Vault:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def transaction(self, change=False):
        db = None
        try:
            db = open_store(self.path)
            db.execute('BEGIN IMMEDIATE' if change else 'BEGIN')
            yield Records(db)
            db.commit()
        except BaseException as exc:
            if db is not None and db.in_transaction:
                db.rollback()
            if isinstance(exc, OperationalError) and ('locked' in str(exc) or 'busy' in str(exc)):
                raise wire.Conflict('the cabinet database is busy') from exc
            raise
        finally:
            if db is not None:
                db.close()

    def capabilities(self):
        with self.transaction() as records:
            tables = ('tape', 'survey', 'draft', 'mount')
            counters = {name: records.db.execute(f'SELECT count(*) FROM {name}').fetchone()[0] for name in tables}
        return {'storage': 'local-sqlite', 'archives': counters}

    def delivery_record(self, name):
        with self.transaction() as records:
            mounted = records.mount(name)
            mounted.reconcile(records.draft(name))
            return mounted


    def draft_record(self, name):
        with self.transaction() as records:
            draft = records.draft(name)
            source = records.tape(draft.scene)
            origin = records.origin(draft.survey.name, draft.survey.revision)
            draft.binding.verify_origin(origin)
            return draft, source, records.cabinet(draft.survey.name)
