"""Network boundary tests; all requests use synthetic temporary data."""
import io
import json
from pathlib import Path
import tempfile
import socket
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from engine import Experiment
from webapp import ExperimentApp
from remote import dependency_path, make_remote_server, close_remote_server, run, Tunnel

dependency_path()
try:
    import waitress
    HAVE_WAITRESS = True
except ImportError:
    HAVE_WAITRESS = False


class RemoteBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = Experiment(Path(self.tmp.name)/'test.sqlite3')
        self.local = ExperimentApp(self.engine, 'remote-test-password')
        self.public = ExperimentApp(self.engine, 'remote-test-password', public=True)
        self.origin = 'https://example-test.trycloudflare.com'

    def tearDown(self):
        self.tmp.cleanup()

    def test_cloudflare_api_diagnostic_is_not_a_participant_url(self):
        tunnel=Tunnel.__new__(Tunnel)
        self.assertIsNone(tunnel.origin_from_line('request failed https://api.trycloudflare.com/tunnel: 429'))
        self.assertIsNone(tunnel.origin_from_line('lookup https://api.trycloudflare.com: getaddrinfo failed'))
        self.assertEqual(tunnel.origin_from_line('| https://actual-test-room.trycloudflare.com |'),
                         'https://actual-test-room.trycloudflare.com')

    def request(self, app, path, data=None, token='', origin=None, host=None, **headers):
        env = {'REQUEST_METHOD': 'GET' if data is None else 'POST',
               'PATH_INFO': path, 'QUERY_STRING': '',
               'HTTP_HOST': host or 'example-test.trycloudflare.com',
               'HTTP_AUTHORIZATION': 'Bearer ' + token, **headers}
        if origin:
            env['HTTP_ORIGIN'] = origin
        if data is not None:
            raw = json.dumps(data).encode()
            env.update(CONTENT_LENGTH=str(len(raw)), CONTENT_TYPE='application/json')
            env['wsgi.input'] = io.BytesIO(raw)
        response = []
        body = b''.join(app(env, lambda status, headers: response.append((int(status[:3]), dict(headers)))))
        status, headers = response[0]
        return status, json.loads(body) if headers['Content-Type'].startswith('application/json') else body

    def test_public_listener_closed_until_exact_origin_is_configured(self):
        self.assertEqual(self.request(self.public, '/')[0], 503)
        self.public.set_public_origin(self.origin)
        self.assertEqual(self.request(self.public, '/', host='localhost:8502')[0], 403)
        self.assertEqual(self.request(self.public, '/')[0], 200)
        for invalid in ('http://example.com', 'https://example.com/', 'https://user@example.com', 'https://example.com:1234'):
            with self.assertRaises(ValueError):
                self.public.set_public_origin(invalid)

    def test_public_admin_denied_even_with_valid_local_admin_token(self):
        self.public.set_public_origin(self.origin)
        status, auth = self.request(self.local, '/api/admin/login', {'password': 'remote-test-password'})
        self.assertEqual(status, 200)
        for path in ('/api/admin/sessions', '/api/admin/export'):
            self.assertEqual(self.request(self.public, path, token=auth['token'])[0], 403)
        for path, data in (('/api/admin/login', {'password': 'remote-test-password'}),
                           ('/api/admin/create', {'mode': 'bot'}),
                           ('/api/admin/stop', {'code': 'anything'})):
            self.assertEqual(self.request(self.public, path, data, auth['token'], self.origin)[0], 403)
        self.assertEqual(len(self.engine.sessions()), 0)

    def test_https_join_and_choice_use_shared_store_and_cross_origin_is_rejected(self):
        self.public.set_public_origin(self.origin)
        code = self.engine.create('bot', timing_profile='standard')
        self.assertEqual(self.request(self.public, '/api/join', {'code': code}, origin='https://other.example')[0], 403)
        self.assertEqual(self.request(self.public, '/api/join', {'code': code}, origin='http://example-test.trycloudflare.com')[0], 403)
        self.assertEqual(self.request(self.public, '/api/join', {'code': code}, origin=self.origin,
                                      HTTP_SEC_FETCH_SITE='cross-site')[0], 403)
        status, auth = self.request(self.public, '/api/join', {'code': code, 'participant_label': 'TEST01'}, origin=self.origin)
        self.assertEqual(status, 200)
        token = auth['token']
        self.assertEqual(self.request(self.public, '/api/ready', {'code': code}, token, self.origin)[0], 200)
        self.assertEqual(self.request(self.public, '/api/choice', {'code': code, 'stage': 'practice',
                         'game': 0, 'turn': 1, 'choice': 1, 'rt': .001}, token, self.origin)[0], 200)
        self.assertEqual(self.request(self.public, '/api/stop', {'code': code}, token, self.origin)[0], 200)
        sid = self.engine.sessions()[0]['id']
        own = next(row for row in self.engine.records(sid) if not row['is_bot'])
        self.assertEqual(own['intent_choice'], 1)
        self.assertEqual(own['record_status'], 'aborted_before_result')
        for path in ('/server.py', '/engine.py', '/experiment.sqlite3', '/.git/config', '/tools/cloudflared.exe'):
            self.assertEqual(self.request(self.public, path)[0], 404)

    def test_local_admin_login_attempts_are_bounded(self):
        for _ in range(10):
            self.assertEqual(self.request(self.local, '/api/admin/login', {'password': 'wrong'})[0], 403)
        self.assertEqual(self.request(self.local, '/api/admin/login', {'password': 'wrong'})[0], 429)

    @unittest.skipUnless(HAVE_WAITRESS, 'Optional remote dependencies are not installed')
    def test_real_waitress_listener_https_proxy_headers_and_shutdown(self):
        self.public.set_public_origin(self.origin)
        server = make_remote_server(self.public)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        code = self.engine.create('bot')
        try:
            request = urllib.request.Request(base + '/api/join',
                       json.dumps({'code': code, 'participant_label': 'PROXY_TEST'}).encode(),
                       {'Content-Type': 'application/json', 'Host': 'example-test.trycloudflare.com', 'Origin': self.origin})
            with urllib.request.urlopen(request, timeout=5) as response:
                self.assertTrue(json.load(response)['token'])
            request = urllib.request.Request(base + '/api/admin/sessions',
                       headers={'Host': 'example-test.trycloudflare.com'})
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(request, timeout=5)
            self.assertEqual(error.exception.code, 403)
        finally:
            close_remote_server(server)
            thread.join(timeout=3)
        self.assertFalse(thread.is_alive())

    @unittest.skipUnless(HAVE_WAITRESS, 'Optional remote dependencies are not installed')
    def test_remote_start_does_not_interrupt_an_already_running_host(self):
        code = self.engine.create('bot')
        token = self.engine.join(code)
        self.engine.ready(code, token)
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            with patch('remote.cloudflared_path', return_value='unused-test-executable'):
                with self.assertRaises(OSError):
                    run('remote-test-password', self.engine.path, occupied.getsockname()[1])
        self.assertEqual(self.engine.view(code, token)['phase'], 'decision')


if __name__ == '__main__':
    unittest.main()
