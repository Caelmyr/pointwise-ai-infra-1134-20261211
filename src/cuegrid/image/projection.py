"""Convert active electrical marks into a mountable grayscale strip."""
from dataclasses import dataclass

from cuegrid.rig import api as rig
from cuegrid.score import api as score
from cuegrid.wire import api as wire

from .pgm import Strip


def render(draft):
    """Project every tick onto one column; unwired rails and blanks read dark."""
    levels = [0] * draft.ticks
    for mark in draft.marks:
        levels[mark.tick] = mark.level
    return Strip(bytes(levels))


@dataclass(frozen=True)
class Mounted:
    draft: str
    cabinet: str
    survey_revision: int
    scene: str
    rail: str
    draft_digest: str
    strip: Strip

    @classmethod
    def build(cls, draft, strip):
        return cls(draft.name, draft.survey.name, draft.survey.revision, draft.scene,
                   draft.rail, draft.fingerprint, strip)

    def view(self):
        return {
            'draft': self.draft, 'cabinet': self.cabinet, 'survey_revision': self.survey_revision,
            'scene': self.scene, 'rail': self.rail, 'draft_digest': self.draft_digest,
            **self.strip.view(),
        }

    def record(self):
        return {**self.view(), 'pgm': wire.to_base64(self.strip.raw())}

    @classmethod
    def parse(cls, data):
        fields = wire.require(data, ('draft', 'cabinet', 'survey_revision', 'scene', 'rail', 'draft_digest',
                                     'width', 'height', 'image_sha256', 'pgm'), 'mounted strip')
        strip = Strip.read(wire.sealed_bytes(fields, 'pgm', 'image_sha256', score.MAX_TICKS + 32))
        if any(fields[key] != value for key, value in strip.view().items()):
            raise wire.Invalid('mounted strip does not match its receipt')
        draft = wire.name(fields['draft'], 'draft')
        cabinet = wire.name(fields['cabinet'], 'cabinet')
        revision = wire.bound(fields['survey_revision'], 1, 1_000_000, 'survey revision')
        scene = wire.name(fields['scene'], 'scene')
        rail = wire.choice(fields['rail'], score.RAILS, 'mounted rail')
        if set(strip.pixels) - {rig.LEVELS['-'], rig.LEVELS['B'], rig.LEVELS[rail]}:
            raise wire.Invalid('mounted strip contains a level from the unwired rail')
        digest = wire.fingerprint(fields['draft_digest'], 'draft digest')
        return cls(draft, cabinet, revision, scene, rail, digest, strip)


    def verify(self, draft):
        if (self.draft, self.cabinet, self.scene, self.survey_revision, self.rail) != (
            draft.name, draft.survey.name, draft.scene, draft.survey.revision, draft.rail,
        ):
            raise wire.Conflict('strip receipt refers to a different preparation')
        if self.draft_digest != draft.fingerprint:
            raise wire.Conflict('strip receipt cannot be traced to its preparation fingerprint')

    def reconcile(self, draft):
        self.verify(draft)
        expected = render(draft).pixels
        if self.strip.pixels != expected:
            raise wire.Conflict('stored light levels differ from the cabinet preparation')
