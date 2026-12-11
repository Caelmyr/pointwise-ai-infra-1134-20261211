"""Read and insert archived documents inside the caller's transaction."""
import json

from cuegrid.image import api as image
from cuegrid.plan import api as plan
from cuegrid.rig import api as rig
from cuegrid.score import api as score
from cuegrid.wire import api as wire


def one(db, sql, parameters, parse):
    row = db.execute(sql, parameters).fetchone()
    return parse(json.loads(row[0])) if row else None


def stored(doc):
    return wire.canonical(doc)


def present(record, detail):
    if record is None:
        raise wire.Missing(detail)
    return record


class Records:
    def __init__(self, db):
        self.db = db

    def find_tape(self, scene):
        row = self.db.execute('SELECT body, digest FROM tape WHERE scene = ?', (scene,)).fetchone()
        if row is None:
            return None
        tape = score.Tape.parse(json.loads(row[0]))
        tape.verify_origin(row[1])
        return tape

    def tape(self, scene):
        return present(self.find_tape(scene), f'no archived scene {scene}')

    def save_tape(self, tape):
        found = self.db.execute('SELECT digest FROM tape WHERE scene = ?', (tape.scene,)).fetchone()
        if found:
            if found[0] != tape.raw_id:
                raise wire.Conflict('scene name already refers to a different original tape')
            return False
        self.db.execute('INSERT INTO tape VALUES (?, ?, ?)', (tape.scene, stored(tape.save()), tape.raw_id))
        return True

    def surveys(self, cabinet, limit=2):
        rows = self.db.execute(
            'SELECT body FROM survey WHERE cabinet = ? ORDER BY revision DESC LIMIT ?', (cabinet, limit),
        )
        return [rig.Cabinet.parse(json.loads(row[0])) for row in rows]

    def cabinet(self, cabinet):
        rows = self.surveys(cabinet, limit=1)
        return present(rows[0] if rows else None, f'no survey for cabinet {cabinet}')

    def save_survey(self, survey):
        rows = self.surveys(survey.name, limit=1)
        previous = rows[0] if rows else None
        rig.validate_revision(previous, survey)
        if survey != previous:
            self.db.execute('INSERT INTO survey VALUES (?, ?, ?)',
                            (survey.name, survey.revision, stored(survey.view())))
        return survey != previous

    def find_draft(self, name):
        return one(self.db, 'SELECT body FROM draft WHERE name = ?', (name,), plan.Draft.parse)

    def draft(self, name):
        return present(self.find_draft(name), f'no prepared draft {name}')

    def save_draft(self, draft):
        self.db.execute('INSERT INTO draft VALUES (?, ?, ?, ?, ?)',
                        (draft.name, draft.scene, draft.survey.name, draft.survey.revision, stored(draft.record())))

    def find_mount(self, draft):
        return one(self.db, 'SELECT body FROM mount WHERE draft = ?', (draft,), image.Mounted.parse)

    def mount(self, name):
        return present(self.find_mount(name), f'no delivered strip for draft {name}')

    def save_mount(self, mount):
        self.db.execute('INSERT INTO mount VALUES (?, ?)', (mount.draft, stored(mount.record())))

    def origin(self, cabinet, revision):
        return present(one(self.db, 'SELECT body FROM survey WHERE cabinet = ? AND revision = ?',
                           (cabinet, revision), rig.Cabinet.parse), f'no origin survey {cabinet}/{revision}')

    def survey_history(self, cabinet):
        rows = self.db.execute('SELECT body FROM survey WHERE cabinet = ? ORDER BY revision', (cabinet,))
        return [rig.Cabinet.parse(json.loads(row[0])) for row in rows]

    def scene_mounts(self, scene):
        rows = self.db.execute(
            'SELECT mount.body FROM draft JOIN mount ON mount.draft = draft.name WHERE scene = ? ORDER BY draft.name',
            (scene,),
        )
        return [image.Mounted.parse(json.loads(row[0])) for row in rows]

    def scene_chain(self, scene):
        source = self.tape(scene)
        rows = self.db.execute('SELECT body FROM draft WHERE scene = ? ORDER BY name', (scene,))
        inventory = []
        for row in rows:
            draft = plan.Draft.parse(json.loads(row[0]))
            plan.verify(draft, source)
            receipt = self.find_mount(draft.name)
            if receipt is not None:
                receipt.reconcile(draft)
            inventory.append({'draft': draft.name, 'revision': draft.survey.revision, 'rail': draft.rail,
                              'delivered': receipt is not None})
        return inventory
