"""CueGrid operator terminal."""
from argparse import ArgumentParser
import sys

from cuegrid import probes
from cuegrid.desk import api as desk
from cuegrid.image import api as image
from cuegrid.reader import api as reader
from cuegrid.wire import api as wire


def parser():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--db', default='cuegrid.sqlite3')
    verbs = cli.add_subparsers(dest='verb', required=True)
    for verb, route in desk.ROUTES.items():
        cmd = verbs.add_parser(verb)
        if route.keyed:
            cmd.add_argument('key')
        if verb == 'load':
            cmd.add_argument('scene')
            cmd.add_argument('path')
            cmd.add_argument('--cuts', default='0')
        elif verb == 'evidence':
            cmd.add_argument('tick', type=int)
        elif verb == 'play':
            cmd.add_argument('--pgm-out')
        elif route.body and verb != 'mount':
            cmd.add_argument('document')
    server = verbs.add_parser('serve')
    server.add_argument('--host', default='127.0.0.1')
    server.add_argument('--port', type=int, default=23190)
    verbs.add_parser('demo')
    bench = verbs.add_parser('bench')
    bench.add_argument('--ticks', type=int, default=2400)
    bench.add_argument('--rounds', type=int, default=5)
    fuzz = verbs.add_parser('fuzz')
    fuzz.add_argument('--rounds', type=int, default=300)
    fuzz.add_argument('--seed', type=int, default=1630)
    return cli


def body(args):
    if args.verb == 'load':
        raw = wire.read_file(args.path, wire.TAPE_LIMIT)
        cuts = reader.chunk_widths(args.cuts)
        return reader.load_body(args.scene, raw, cuts)
    if args.verb == 'evidence':
        return {'tick': args.tick}
    if args.verb == 'mount':
        return {}
    return wire.document_at(args.document) if hasattr(args, 'document') else None


def main():
    args = parser().parse_args()
    station = desk.Workstation(args.db)
    try:
        if args.verb == 'serve':
            desk.serve(station, args.host, wire.bound(args.port, 0, 65535, 'port'))
            return 0
        if args.verb in ('demo', 'bench', 'fuzz'):
            result = getattr(probes, args.verb)(args)
        else:
            result = desk.dispatch(station, args.verb, getattr(args, 'key', None), body(args))
        if args.verb == 'play' and args.pgm_out:
            image.write_playback(result, args.pgm_out)
        print(wire.canonical(result))
        return 0
    except (wire.Invalid, wire.Conflict, wire.Missing, OSError) as exc:
        print(wire.canonical({'error': str(exc)}), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    sys.exit(main())
