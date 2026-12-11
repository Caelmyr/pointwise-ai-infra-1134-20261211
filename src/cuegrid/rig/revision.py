"""Semantics of cabinet re-survey and the electrical output selector."""
from dataclasses import dataclass

from cuegrid.score import api as score
from cuegrid.wire import api as wire

from .cabinet import LEVELS


def validate_revision(before, after):
    if before is None or before == after:
        return
    if before.name != after.name or after.revision != before.revision + 1:
        raise wire.Conflict('cabinet update must follow its current survey revision')


@dataclass(frozen=True)
class Selector:
    rail: str

    def __post_init__(self):
        wire.choice(self.rail, score.RAILS, 'selected rail')

    def enables(self, code):
        return code in ('B', self.rail)

    def level(self, code):
        wire.choice(code, score.CODES, 'cue')
        return LEVELS[code] if self.enables(code) else 0

    def electrical_card(self):
        return {
            'common': 'B',
            'additional': self.rail,
            'blocked': [rail for rail in score.RAILS if rail != self.rail],
            'levels': {cue: self.level(cue) for cue in score.CODES},
        }


@dataclass(frozen=True)
class Change:
    cabinet: str
    before: int
    after: int
    removed: tuple
    restored: tuple

    @classmethod
    def between(cls, prior, following):
        if prior is None:
            return cls(following.name, 0, following.revision, (), following.ready)
        if prior.name != following.name or prior.revision > following.revision:
            raise wire.Invalid('survey comparison requires an ordered history for one cabinet')
        old = set(prior.ready)
        new = set(following.ready)
        return cls(following.name, prior.revision, following.revision,
                   tuple(rail for rail in score.RAILS if rail in old - new),
                   tuple(rail for rail in score.RAILS if rail in new - old))

    def record(self):
        return {'cabinet': self.cabinet, 'from': self.before, 'to': self.after,
                'removed': list(self.removed), 'newly_ready': list(self.restored)}

    def affects(self, rail):
        wire.choice(rail, score.RAILS, 'survey rail')
        return rail in self.removed or rail in self.restored


def timeline(surveys):
    prior, changes = None, []
    for current in surveys:
        validate_revision(prior, current)
        changes.append(Change.between(prior, current).record())
        prior = current
    return changes


@dataclass(frozen=True)
class Binding:
    """Identity of a physical survey explicitly associated with a prepared strip."""
    cabinet: str
    revision: int
    fingerprint: str
    rail: str

    @classmethod
    def prepare(cls, survey, rail):
        survey.require(rail)
        return cls(survey.name, survey.revision, survey.fingerprint, rail)

    def verify_origin(self, survey):
        if (survey.name, survey.revision, survey.fingerprint) != (self.cabinet, self.revision, self.fingerprint):
            raise wire.Conflict('preparation survey disagrees with the cabinet history')
        survey.require(self.rail)

    def record(self):
        return {'cabinet': self.cabinet, 'revision': self.revision, 'survey_digest': self.fingerprint,
                'rail': self.rail}

    def review(self, current):
        if current.name != self.cabinet or current.revision < self.revision:
            raise wire.Conflict('physical survey predates preparation or names a different cabinet')
        return {
            **self.record(), 'current_revision': current.revision,
            'current_digest': current.fingerprint, 'selected_ready': current.has(self.rail),
        }


def availability_over(surveys):
    if not surveys:
        return {}
    intervals = {rail: [] for rail in score.RAILS}
    for rail in score.RAILS:
        opened = None
        for survey in surveys:
            if survey.has(rail):
                if opened is None:
                    opened = survey.revision
            elif opened is not None:
                intervals[rail].append([opened, survey.revision])
                opened = None
        if opened is not None:
            intervals[rail].append([opened, None])
    return intervals
