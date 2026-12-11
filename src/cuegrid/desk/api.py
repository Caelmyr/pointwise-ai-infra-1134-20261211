"""Serve cabinet workflows on the local TCP transport."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cuegrid.wire import api as wire

from .routes import ROUTES, dispatch, parse_path
from .station import Workstation


def handler_for(station):
    class Handler(BaseHTTPRequestHandler):
        def _body(self, verb):
            if not ROUTES[verb].body:
                return None
            if self.headers.get('Transfer-Encoding') or self.headers.get_content_type() != 'application/json':
                raise wire.Invalid('use a length-delimited JSON request')
            count = self.headers.get('Content-Length', '')
            if not count.isascii() or not count.isdigit() or len(count) > 8:
                raise wire.Invalid('a JSON content length is required')
            length = wire.bound(int(count), 1, wire.DOC_LIMIT, 'content length')
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise wire.Invalid('incomplete request body')
            return wire.json_document(raw)

        def _answer(self):
            status = 200
            try:
                verb, key = parse_path(self.command, self.path)
                data = dispatch(station, verb, key, self._body(verb))
            except (wire.Invalid, wire.Conflict, wire.Missing) as error:
                status = {wire.Invalid: 400, wire.Conflict: 409, wire.Missing: 404}[type(error)]
                data = {'error': str(error)}
            except (OSError, ValueError):
                status, data = 400, {'error': 'invalid operator request'}
            raw = wire.canonical(data).encode('ascii') + b'\n'
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = _answer
        do_POST = _answer

    return Handler


def serve(station, host, port):
    with ThreadingHTTPServer((host, port), handler_for(station)) as server:
        host, port = server.server_address
        print(wire.canonical({'listening': f'http://{host}:{port}'}), flush=True)
        server.serve_forever()
