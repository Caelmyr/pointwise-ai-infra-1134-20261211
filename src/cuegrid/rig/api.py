"""Physical cabinets and fixed rail losses."""
from cuegrid.wire import api as wire

from .cabinet import LEVELS, Cabinet
from .revision import Binding, Change, availability_over, Selector, timeline, validate_revision


def survey_view(current, initial=None):
    changes = Change.between(initial, current).record()
    return {
        **current.view(), 'fingerprint': current.fingerprint, 'capacity': current.capacity(),
        'removed': changes['removed'], 'newly_ready': changes['newly_ready'],
        'rails': {rail: Selector(rail).electrical_card() for rail in current.ready},
    }


def history_view(cabinet, surveys):
    views = [current.view() for current in surveys]
    if any(record['cabinet'] != cabinet for record in views):

        raise wire.Invalid('survey ledger includes a different cabinet')
    return {'cabinet': cabinet, 'surveys': views, 'changes': timeline(surveys),
            'ready_intervals': availability_over(surveys)}


def check_handoff(origin, current, rail):
    binding = Binding.prepare(origin, rail)
    return binding.review(current)


def revision_diff(older, newer):
    change = Change.between(older, newer)
    return {**change.record(), 'affected': [outlet['rail'] for outlet in newer.capacity()['outlets']
                                            if change.affects(outlet['rail'])]}
