"""Shop operations shared by the operator terminal and the cabinet service."""
from cuegrid.image import api as image
from cuegrid.plan import api as plan
from cuegrid.reader import api as reader
from cuegrid.rig import api as rig
from cuegrid.vault import api as vault
from cuegrid.wire import api as wire


class Workstation:
    def __init__(self, database):
        self.vault = vault.Vault(database)

    def health(self, key, body):
        return {'product': 'CueGrid', **self.vault.capabilities()}

    def load(self, key, body):
        scene, fragments = reader.record_request(body)
        tape = reader.read_tape(scene, fragments)
        with self.vault.transaction(change=True) as records:
            created = records.save_tape(tape)
        return {**tape.card(), 'created': created, 'transport': reader.signed_profile(fragments, tape)}

    def scene(self, key, body):
        with self.vault.transaction() as records:
            return records.tape(key).card()

    def evidence(self, key, body):
        field = wire.one_of(body, (('tick',), ('bit',), ('first_byte', 'last_byte'), ('compare_with',)),
                            'evidence request')
        with self.vault.transaction() as records:
            tape = records.tape(key)
            if 'tick' in field:
                return tape.lookup(field['tick'])
            if 'bit' in field:
                return tape.tick_at(field['bit'])
            if 'compare_with' in field:
                from cuegrid.score import api as score

                other = records.tape(wire.name(field['compare_with'], 'comparison scene'))
                return score.compare(tape, other)
            return tape.raw_window(field['first_byte'], field['last_byte'])

    def survey(self, key, body):
        survey = rig.Cabinet.parse(body)
        with self.vault.transaction(change=True) as records:
            created = records.save_survey(survey)
            rows = records.surveys(survey.name)
            return {**rig.survey_view(rows[0], rows[1] if len(rows) > 1 else None), 'created': created}

    def cabinet(self, key, body):
        with self.vault.transaction() as records:
            rows = records.surveys(key)
            if not rows:
                raise wire.Missing(f'no survey for cabinet {key}')
            return rig.survey_view(rows[0], rows[1] if len(rows) > 1 else None)

    def prepare(self, key, body):
        return self._prepare(key, plan.Request.parse(body, 'manual'))

    def auto(self, key, body):
        return self._prepare(key, plan.Request.parse(body, 'auto'))

    def _prepare(self, key, request):
        with self.vault.transaction(change=True) as records:
            tape = records.tape(request.scene)
            draft = records.find_draft(key)
            if draft is not None:
                if not request.matches(draft):
                    raise wire.Conflict('draft name already refers to a different preparation')
                return {**plan.report(draft, tape), 'created': False}
            draft = plan.prepare(key, request, tape, records.cabinet(request.cabinet))
            records.save_draft(draft)
            return {**plan.report(draft, tape), 'created': True}

    def draft(self, key, body):
        draft, source, cabinet = self.vault.draft_record(key)
        return {**plan.report(draft, source), 'handoff': rig.check_handoff(draft.survey, cabinet, draft.rail)}

    def _fresh_mount(self, records, draft):
        plan.verify(draft, records.tape(draft.scene))
        draft.binding.verify_origin(records.origin(draft.survey.name, draft.survey.revision))
        current = records.cabinet(draft.survey.name)
        if not current.has(draft.rail):
            raise wire.Conflict(
                f'rail {draft.rail} is unavailable at cabinet {draft.survey.name}; '
                'prepare a new draft against the current survey')
        mounted = image.Mounted.build(draft, image.render(draft))
        records.save_mount(mounted)
        return mounted

    def mount(self, key, body):
        wire.empty(body, 'mount request')
        with self.vault.transaction(change=True) as records:
            existing = records.find_mount(key)
            if existing is not None:
                return {**existing.view(), 'created': False}
            mounted = self._fresh_mount(records, records.draft(key))
            return {**mounted.view(), 'created': True}

    def play(self, key, body):
        return image.playback(self.vault.delivery_record(key))

    def history(self, key, body):
        with self.vault.transaction() as records:
            records.cabinet(key)
            return rig.history_view(key, records.survey_history(key))

    def timeline(self, key, body):
        from cuegrid.score import api as score

        with self.vault.transaction() as records:
            tape = records.tape(key)
            if body is None:
                return score.row_export(tape)
            window = wire.require(body, ('start', 'end'), 'tick window')
            return tape.summarize(window['start'], window['end'])

    def deliveries(self, key, body):
        with self.vault.transaction() as records:
            records.tape(key)
            return {'scene': key, 'preparations': records.scene_chain(key), 'mounts': [receipt.view() for receipt in records.scene_mounts(key)]}

    def window(self, key, body):
        return self.timeline(key, body)

    def sample(self, key, body):
        interval = wire.require(body, ('start', 'end'), 'sample interval')
        return image.readout(self.vault.delivery_record(key), interval['start'], interval['end'])
