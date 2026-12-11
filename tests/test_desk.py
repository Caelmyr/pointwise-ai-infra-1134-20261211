import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from urllib.request import urlopen
from http.server import ThreadingHTTPServer

from cuegrid.desk import api as desk
from cuegrid.reader import api as reader
from cuegrid.wire import api as wire


SCENE = b'CG1\nB\nF\nF\n.\n'
SURVEY = {'cabinet': 'table', 'revision': 1, 'available': ['F', 'S']}
MANUAL = {'scene': 'arrival', 'cabinet': 'table', 'rail': 'F'}


class TestDesk(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'shop.sqlite3'
        self.station = desk.Workstation(self.db)

    def send(self, verb, key=None, body=None):
        return desk.dispatch(self.station, verb, key, body)

    def prepare(self):
        self.send('load', body=reader.load_body('arrival', SCENE, (1, 0, 3)))
        self.send('survey', body=SURVEY)
        return self.send('prepare', 'first', MANUAL)

    def test_method_and_path_agree_with_routes(self):
        routes = self.send('routes')['routes']
        self.assertIn({'verb': 'mount', 'method': 'POST', 'path': '/mount/{id}'}, routes)
        self.assertEqual(desk.parse_path('POST', '/mount/first'), ('mount', 'first'))
        with self.assertRaises(wire.Invalid):
            desk.parse_path('GET', '/mount/first')
        with self.assertRaises(wire.Missing):
            desk.parse_path('GET', '/mount/first/extra')

    def test_full_operator_chain_keeps_source_and_delivery_separate(self):
        draft = self.prepare()
        evidence = self.send('evidence', 'arrival', {'tick': 1})
        self.assertEqual(evidence['raw_hex'], '46')
        self.assertEqual(self.send('deliveries', 'arrival')['mounts'], [])
        mount = self.send('mount', 'first', {})
        self.assertEqual(mount['draft_digest'], draft['fingerprint'])
        self.assertEqual(self.send('sample', 'first', {'start': 1, 'end': 3})['levels'], [128, 128])
        self.assertEqual(self.send('timeline', 'arrival')['ticks'], 3)
        self.assertEqual(self.send('window', 'arrival', {'start': 1, 'end': 3})['counts']['F'], 2)

    def test_repeated_mount_does_not_issue_new_material(self):
        self.prepare()
        initial = self.send('mount', 'first', {})
        self.station = desk.Workstation(self.db)
        retry = self.send('mount', 'first', {})
        self.assertFalse(retry['created'])
        self.assertEqual(retry['image_sha256'], initial['image_sha256'])
        self.assertEqual(self.send('health')['archives']['mount'], 1)
        self.assertEqual(self.send('play', 'first')['image_sha256'], initial['image_sha256'])

    def test_invalid_upload_has_no_scene_or_partial_archive(self):
        malformed = reader.load_body('arrival', SCENE + b'-\n', 'byte')
        with self.assertRaises(wire.Invalid):
            self.send('load', body=malformed)
        with self.assertRaises(wire.Missing):
            self.send('scene', 'arrival')
        self.assertEqual(self.send('health')['archives']['tape'], 0)

    def test_cli_and_http_shared_station_keeps_prepared_history(self):
        self.prepare()
        self.send('survey', body={**SURVEY, 'revision': 2, 'available': ['S']})
        self.assertEqual(self.send('cabinet', 'table')['removed'], ['F'])
        self.assertEqual(self.send('draft', 'first')['survey']['revision'], 1)
        self.assertFalse(self.send('draft', 'first')['handoff']['selected_ready'])
        self.assertFalse(self.send('prepare', 'first', MANUAL)['created'])
        self.assertEqual(self.send('history', 'table')['ready_intervals']['F'], [[1, 2]])

    def test_http_health_opens_real_tcp_service(self):
        with ThreadingHTTPServer(('127.0.0.1', 0), desk.handler_for(self.station)) as server:
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01})
            thread.start()
            try:
                with urlopen(f'http://127.0.0.1:{server.server_port}/healthz', timeout=1) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(json.load(response)['product'], 'CueGrid')
            finally:
                server.shutdown()
                thread.join(timeout=1)

    def test_draft_retry_is_readonly_with_original_selection(self):
        initial = self.prepare()
        with self.assertRaises(wire.Conflict):
            self.send('prepare', 'first', {**MANUAL, 'rail': 'S'})
        self.station = desk.Workstation(self.db)
        retry = self.send('prepare', 'first', MANUAL)
        self.assertFalse(retry['created'])
        self.assertEqual(retry['fingerprint'], initial['fingerprint'])
        self.assertEqual(retry['rail'], 'F')
        self.assertEqual(self.send('health')['archives']['draft'], 1)

    def test_mount_request_with_extra_fields_creates_no_receipt(self):
        self.prepare()
        with self.assertRaises(wire.Invalid):
            self.send('mount', 'first', {'rail': 'S'})
        self.assertEqual(self.send('health')['archives']['mount'], 0)
        self.assertFalse(self.send('deliveries', 'arrival')['preparations'][0]['delivered'])
