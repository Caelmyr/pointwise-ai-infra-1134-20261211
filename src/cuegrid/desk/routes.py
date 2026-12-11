"""Operator verbs and their corresponding transport contract."""
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from cuegrid.wire import api as wire


@dataclass(frozen=True)
class Route:
    path: str
    keyed: bool = False
    body: bool = False

    @property
    def method(self):
        return 'POST' if self.body else 'GET'


ROUTES = {
    'health': Route('healthz'), 'routes': Route('routes'), 'load': Route('load', body=True), 'scene': Route('scene', keyed=True),
    'evidence': Route('evidence', keyed=True, body=True), 'survey': Route('survey', body=True),
    'cabinet': Route('cabinet', keyed=True), 'prepare': Route('prepare', keyed=True, body=True),
    'auto': Route('auto', keyed=True, body=True), 'draft': Route('draft', keyed=True),
    'mount': Route('mount', keyed=True, body=True), 'play': Route('play', keyed=True),
    'history': Route('history', keyed=True), 'timeline': Route('timeline', keyed=True),
    'deliveries': Route('deliveries', keyed=True), 'window': Route('window', keyed=True, body=True),
    'sample': Route('sample', keyed=True, body=True),
}


def parse_path(method, path):
    url = urlsplit(path)
    if url.query or url.fragment or not url.path.startswith('/'):
        raise wire.Invalid('operator routes accept only a path')
    parts = url.path[1:].split('/')
    for verb, route in ROUTES.items():
        if parts[0] != route.path or len(parts) != (2 if route.keyed else 1):
            continue
        if method != route.method:
            raise wire.Invalid(f'route requires {route.method}')
        return verb, unquote(parts[1]) if route.keyed else None
    raise wire.Missing('unrecognized operator route')


def dispatch(station, verb, key=None, body=None):
    if verb == 'routes':
        return {'routes': [{'verb': item, 'method': route.method,
                            'path': '/' + route.path + ('/{id}' if route.keyed else '')}
                           for item, route in ROUTES.items()]}
    route = ROUTES[verb]
    identifier = wire.name(key, 'route identifier') if route.keyed else None
    return getattr(station, verb)(identifier, body)
