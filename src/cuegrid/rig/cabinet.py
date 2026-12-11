"""A small cabinet's durable output rails and their physical levels."""
from dataclasses import dataclass

from cuegrid.score import api as score
from cuegrid.wire import api as wire


LEVELS = {'B': 64, 'F': 128, 'S': 255, '-': 0}


@dataclass(frozen=True)
class Cabinet:
    name: str
    revision: int
    ready: tuple

    @classmethod
    def parse(cls, document):
        fields = wire.require(document, ('cabinet', 'revision', 'available'), 'cabinet survey')
        name = wire.name(fields['cabinet'], 'cabinet')
        revision = wire.bound(fields['revision'], 1, 1_000_000, 'revision')
        values = wire.array(fields['available'], 1, len(score.RAILS), 'ready rails')
        rails = tuple(wire.choice(value, score.RAILS, 'rail') for value in values)
        if len(set(rails)) != len(rails):
            raise wire.Invalid('a physical rail is reported twice')
        return cls(name, revision, tuple(rail for rail in score.RAILS if rail in rails))

    def view(self):
        return {'cabinet': self.name, 'revision': self.revision, 'available': list(self.ready)}

    @property
    def fingerprint(self):
        return wire.identity(self.view())

    def require(self, rail):
        if rail not in self.ready:
            raise wire.Conflict(f'rail {rail} is unavailable at cabinet {self.name}')

    def has(self, rail):
        wire.choice(rail, score.RAILS, 'cabinet rail')
        return rail in self.ready

    def outlet(self, rail):
        return {'rail': rail, 'ready': self.has(rail), 'active_level': LEVELS[rail]}

    @property
    def default_rail(self):
        return self.ready[0]

    def capacity(self):
        return {'base_rail': 'B', 'auxiliary_sockets': 1, 'outlets': [self.outlet(rail) for rail in score.RAILS]}

    def without(self, rail):
        self.require(rail)
        return Cabinet.parse({'cabinet': self.name, 'revision': self.revision + 1,
                              'available': [other for other in self.ready if other != rail]})
