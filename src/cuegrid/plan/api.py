"""Operations for preparing and inspecting a taped scene."""
from cuegrid.wire import api as wire

from .draft import Draft, Mark
from .layout import Request, active_marks, dark_ticks, prepare, rank_ready


def verify(draft, tape):
    if draft.scene != tape.scene or draft.raw_id != tape.raw_id:
        raise wire.Conflict('draft refers to a different recording')
    if draft.ticks != len(tape.cues) or draft.marks != active_marks(tape, draft.rail):
        raise wire.Conflict('draft marks do not agree with archived cue timing')


def report(draft, tape):
    verify(draft, tape)
    alternatives = rank_ready(tape, draft.survey)
    return {
        **draft.record(), 'fingerprint': draft.fingerprint, 'dark': dark_ticks(tape, draft),
        'active_count': len(draft.marks), 'logical_id': tape.logical_id,
        'summary': tradeoff(draft, tape), 'alternatives': alternatives,
        'socket_summary': alternatives_summary(tape.card()['counts'], alternatives),
    }


def tradeoff(draft, tape):
    """Describe lost physical beats from a validated preparation."""
    from cuegrid.rig import api as rig

    verify(draft, tape)
    selector = rig.Selector(draft.rail)
    values = {'common': 0, 'auxiliary': 0, 'blank': 0, 'unwired': 0}
    for cue in tape.cues:
        if cue.code == 'B':
            values['common'] += 1
        elif cue.code == '-':
            values['blank'] += 1
        elif selector.enables(cue.code):
            values['auxiliary'] += 1
        else:
            values['unwired'] += 1
    return values


def trace(draft, tape, tick):
    verify(draft, tape)
    source = tape.lookup(tick)
    for mark in draft.marks:
        if tick == mark.tick:
            return {**source, 'draft': draft.name, 'level': mark.level, 'circuit': draft.rail}
        if mark.tick > tick:
            break
    return {**source, 'draft': draft.name, 'level': 0, 'circuit': draft.rail}


def alternatives_summary(counts, rows):
    return {
        'available_rails': [row['rail'] for row in rows],
        'common_ticks': counts['B'], 'programmed_blanks': counts['-'],
        'most_optional_ticks': max(row['lit'] for row in rows),
    }
