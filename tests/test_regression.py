"""End-to-end regressions driven through the shipped CLI and HTTP entries.

Both tests are fully offline, use only the Python 3.11 standard library and
replay the complete tour: packed CG2 import across arbitrary cuts, the bad
partial tape, the rail outage and the binary PGM read-back.
"""
import base64
import json
import os
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import sleep
from unittest import TestCase
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from threading import Thread

from cuegrid.desk import api as desk
from cuegrid.desk.api import handler_for
from cuegrid.reader import api as reader


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = os.path.join(ROOT, 'examples')
ENV = {**os.environ, 'PYTHONPATH': os.path.join(ROOT, 'src')}


class CliRegression(TestCase):
    def run_cli(self, *args, db):
        result = subprocess.run(
            [sys.executable, '-m', 'cuegrid', '--db', db, *args],
            cwd=ROOT, env=ENV, capture_output=True, text=True, timeout=30, check=False)
        if result.returncode != 0:
            self.fail(f'cuegrid {args} failed: {result.stderr.strip()}')
        return json.loads(result.stdout)

    def test_cg2_tour_replays_offline_from_the_command_line(self):
        with TemporaryDirectory() as temp:
            db = os.path.join(temp, 'shop.sqlite3')
            cg2 = os.path.join(EXAMPLES, 'finale.cg2')
            cg1 = os.path.join(EXAMPLES, 'finale.cg1')
            partial = os.path.join(EXAMPLES, 'partial.cg2')

            loaded = self.run_cli('load', 'finale', cg2, '--cuts', '2,0,3,1', db=db)
            self.assertEqual((loaded['format'], loaded['ticks']), ('CG2', 8))
            legacy = self.run_cli('load', 'legacy', cg1, '--cuts', 'byte', db=db)
            self.assertEqual(legacy['logical_id'], loaded['logical_id'])

            bad = subprocess.run([sys.executable, '-m', 'cuegrid', '--db', db,
                                  'load', 'bad', partial, '--cuts', 'byte'],
                                 cwd=ROOT, env=ENV, capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)
            self.assertIn('middle of a code', bad.stderr)
            self.assertEqual(self.run_cli('health', db=db)['archives']['tape'], 2)

            self.run_cli('survey', os.path.join(EXAMPLES, 'survey.json'), db=db)
            auto = self.run_cli('auto', 'spot', os.path.join(EXAMPLES, 'automatic.json'), db=db)
            self.assertEqual(auto['rail'], 'S')
            self.run_cli('survey', os.path.join(EXAMPLES, 'survey-updated.json'), db=db)
            blocked = subprocess.run([sys.executable, '-m', 'cuegrid', '--db', db,
                                      'mount', 'spot'], cwd=ROOT, env=ENV,
                                     capture_output=True, text=True)
            self.assertEqual(blocked.returncode, 2)
            self.assertIn('rail S is unavailable', blocked.stderr)

            manual_f = os.path.join(temp, 'f.json')
            with open(manual_f, 'w') as handle:
                json.dump({'scene': 'finale', 'cabinet': 'table', 'rail': 'F'}, handle)
            self.run_cli('prepare', 'diffuse', manual_f, db=db)
            mounted = self.run_cli('mount', 'diffuse', db=db)
            playback = self.run_cli('play', 'diffuse', '--pgm-out',
                                    os.path.join(temp, 'strip.pgm'), db=db)
            self.assertEqual(playback['image_sha256'], mounted['image_sha256'])
            with open(os.path.join(temp, 'strip.pgm'), 'rb') as handle:
                artifact = handle.read()
            self.assertEqual(artifact, base64.b64decode(playback['pgm']))
            self.assertTrue(artifact.startswith(b'P5\n8 1\n255\n'))
            self.assertEqual(artifact[len(b'P5\n8 1\n255\n'):],
                             bytes((64, 128, 0, 128, 0, 0, 0, 128)))


class HttpRegression(TestCase):
    def post(self, path, document):
        request = Request(self.url + path, data=json.dumps(document).encode(),
                          headers={'Content-Type': 'application/json'}, method='POST')
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            return error.code, json.load(error)

    def get(self, path):
        with urlopen(self.url + path, timeout=5) as response:
            return json.load(response)

    def test_http_chunks_and_play_serve_the_same_binary_artifact(self):
        with TemporaryDirectory() as temp:
            db = os.path.join(temp, 'shop.sqlite3')
            station = desk.Workstation(db)
            self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(station))
            thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.01})
            thread.start()
            try:
                self.url = f'http://127.0.0.1:{self.server.server_port}'
                raw = open(os.path.join(EXAMPLES, 'finale.cg2'), 'rb').read()
                chunks = ['', base64.b64encode(raw[:4]).decode(),
                          *[base64.b64encode(raw[i:i + 1]).decode()
                            for i in range(4, len(raw))]]
                status, loaded = self.post('/load', {'scene': 'finale', 'chunks': chunks})
                self.assertEqual(status, 200)
                self.assertEqual(loaded['transport']['empty_fragments'], 1)
                self.assertEqual(loaded['ticks'], 8)

                partial = open(os.path.join(EXAMPLES, 'partial.cg2'), 'rb').read()
                status, error = self.post('/load', {'scene': 'bad', 'chunks': [
                    base64.b64encode(partial).decode()]})
                self.assertEqual((status, error['error'])[0], 400)

                self.post('/survey', {'cabinet': 'table', 'revision': 1, 'available': ['F', 'S']})
                self.post('/prepare/first', {'scene': 'finale', 'cabinet': 'table', 'rail': 'F'})
                status, mounted = self.post('/mount/first', {})
                self.assertEqual(status, 200)
                playback = self.get('/play/first')
                self.assertEqual(playback['image_sha256'], mounted['image_sha256'])
                pixels = base64.b64decode(playback['pgm'])[len(b'P5\n8 1\n255\n'):]
                self.assertEqual(pixels, bytes((64, 128, 0, 128, 0, 0, 0, 128)))
                evidence = self.post('/evidence/finale', {'tick': 1})[1]
                self.assertEqual(evidence['bits'], [41, 43])
            finally:
                self.server.shutdown()
                thread.join(timeout=2)
                self.server.server_close()
