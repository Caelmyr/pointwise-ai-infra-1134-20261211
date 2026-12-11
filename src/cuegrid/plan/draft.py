"""Hold a projection together with the physical survey used to prepare it."""
from dataclasses import dataclass

from cuegrid.rig import api as rig
from cuegrid.score import api as score
from cuegrid.wire import api as wire


@dataclass(frozen=True)
class Mark:
    tick: int
    code: str
    level: int

    def record(self):
        return {'tick': self.tick, 'code': self.code, 'level': self.level}

    @classmethod
    def parse(cls, data, ticks, selector):
        fields = wire.require(data, ('tick', 'code', 'level'), 'draft mark')
        tick = wire.bound(fields['tick'], 0, ticks - 1, 'marked tick')
        code = wire.choice(fields['code'], ('B', selector.rail), 'active cue')
        level = wire.bound(fields['level'], 1, 255, 'active level')
        if level != selector.level(code):
            raise wire.Invalid('active mark has the wrong electrical level')
        return cls(tick, code, level)


@dataclass(frozen=True)
class Draft:
    name: str
    scene: str
    raw_id: str
    survey: rig.Cabinet
    rail: str
    ticks: int
    marks: tuple
    mode: str

    def record(self):
        return {
            'draft': self.name, 'scene': self.scene, 'raw_id': self.raw_id,
            'survey': self.survey.view(), 'rail': self.rail, 'ticks': self.ticks,
            'marks': [mark.record() for mark in self.marks], 'mode': self.mode,
        }

    @property
    def fingerprint(self):
        return wire.identity(self.record())

    @classmethod
    def parse(cls, data):
        fields = wire.require(data, ('draft', 'scene', 'raw_id', 'survey', 'rail', 'ticks', 'marks', 'mode'), 'draft')
        draft = wire.name(fields['draft'], 'draft')
        scene = wire.name(fields['scene'], 'scene')
        raw_id = wire.fingerprint(fields["raw_id"], "tape digest")
        survey = rig.Cabinet.parse(fields['survey'])
        rail = wire.choice(fields['rail'], score.RAILS, 'rail')
        survey.require(rail)
        selector = rig.Selector(rail)
        ticks = wire.bound(fields['ticks'], 1, score.MAX_TICKS, 'ticks')
        source = wire.array(fields['marks'], 0, ticks, 'marks')
        marks = tuple(Mark.parse(item, ticks, selector) for item in source)
        positions = [mark.tick for mark in marks]
        wire.ordered(positions, 'marked ticks')
        mode = wire.choice(fields['mode'], ('manual', 'auto'), 'draft mode')
        return cls(draft, scene, raw_id, survey, rail, ticks, marks, mode)

    @property
    def binding(self):
        return rig.Binding.prepare(self.survey, self.rail)
