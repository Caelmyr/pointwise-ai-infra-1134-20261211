"""Shape a scene for the circuit wired to the additional cabinet socket."""
from dataclasses import dataclass

from cuegrid.rig import api as rig
from cuegrid.score import api as score
from cuegrid.wire import api as wire

from .draft import Draft, Mark


def choose_rail(tape, survey):
    """Choose the ready rail that keeps the most programmed beats lit.

    Ties resolve toward the spotlight (S), matching the original preference
    for the stronger action light, so the same programme and survey always
    pick the same socket. When no optional cue is programmed the first ready
    rail wins.
    """
    counts = tape.card()['counts']
    ready = set(survey.ready)
    candidates = [rail for rail in score.RAILS if rail in ready]
    return max(candidates, key=lambda rail: (counts[rail], score.RAILS.index(rail)),
               default=survey.default_rail)


def active_marks(tape, rail):
    selector = rig.Selector(rail)
    return tuple(
        Mark(tick, cue.code, selector.level(cue.code))
        for tick, cue in enumerate(tape.cues) if selector.enables(cue.code)
    )


@dataclass(frozen=True)
class Request:
    scene: str
    cabinet: str
    rail: str | None

    @classmethod
    def parse(cls, data, mode):
        keys = ('scene', 'cabinet', 'rail') if mode == 'manual' else ('scene', 'cabinet')
        fields = wire.require(data, keys, f'{mode} preparation')
        return cls(
            wire.name(fields['scene'], 'scene'), wire.name(fields['cabinet'], 'cabinet'),
            wire.choice(fields['rail'], score.RAILS, 'rail') if mode == 'manual' else None,
        )

    def matches(self, draft):
        return (
            self.scene == draft.scene and self.cabinet == draft.survey.name and
            (draft.mode == 'auto' if self.rail is None else self.rail == draft.rail and draft.mode == 'manual')
        )


def prepare(name, request, tape, survey):
    if tape.scene != request.scene or survey.name != request.cabinet:
        raise wire.Conflict('preparation target differs from the archived scene or cabinet')
    rail = request.rail or choose_rail(tape, survey)
    survey.require(rail)
    return Draft(
        name, tape.scene, tape.raw_id, survey, rail, len(tape.cues),
        active_marks(tape, rail), 'manual' if request.rail else 'auto',
    )


def dark_ticks(tape, draft):
    selector = rig.Selector(draft.rail)
    return [
        {'tick': tick, 'code': cue.code, 'cause': 'blank' if cue.code == '-' else 'unwired'}
        for tick, cue in enumerate(tape.cues) if not selector.enables(cue.code)
    ]


def rank_ready(tape, survey):
    counts = tape.card()['counts']
    return [{'rail': rail, 'lit': counts[rail], 'unwired': sum(counts[other] for other in score.RAILS if other != rail)}
            for rail in survey.ready]
