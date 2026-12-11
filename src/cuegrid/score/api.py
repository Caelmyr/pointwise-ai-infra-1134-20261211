"""Archived programme and cue evidence operations."""
from .cues import CODES, MAX_TICKS, RAILS, Cue, evidence_widths, verify_evidence
from .tape import Tape


def row_export(tape):
    return {
        **tape.card(),
        'evidence_widths': evidence_widths(tape.cues), 'coverage': tape.range_card(),
        'cues': [dict(cue.record(), tick=tick) for tick, cue in enumerate(tape.cues)],
    }


def cue_times(tape, code):
    return [index for index, cue in enumerate(tape.cues) if cue.code == code]


def compare(reference, candidate):
    left = [cue.code for cue in reference.cues]
    right = [cue.code for cue in candidate.cues]
    different = []
    for tick in range(max(len(left), len(right))):
        old = left[tick] if tick < len(left) else None
        new = right[tick] if tick < len(right) else None
        if old != new:
            different.append({'tick': tick, 'reference': old, 'candidate': new})
    return {
        'reference': reference.scene, 'candidate': candidate.scene, 'same_timing': not different,
        'same_recording': reference.raw_id == candidate.raw_id, 'different': different,
    }
