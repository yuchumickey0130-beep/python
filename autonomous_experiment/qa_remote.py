"""Opt-in real HTTPS tunnel smoke test, using ONLY a temporary database."""
import json
import argparse
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time
import urllib.error
import urllib.request

from engine import Experiment
from remote import open_tunnel, make_remote_server, close_remote_server
from webapp import ExperimentApp
from server import start_scheduler


def request(base, path, data=None, token=''):
    raw = None if data is None else json.dumps(data).encode()
    headers = {'Origin': base, 'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, raw, headers), timeout=15) as response:
            body = response.read()
            return response.status, json.loads(body) if response.headers['Content-Type'].startswith('application/json') else body
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--provider', choices=('cloudflare', 'localhost-run'), default='cloudflare')
    parser.add_argument('--browser-fixture',type=Path,help='Keep synthetic HTTPS fixture alive for external-browser QA')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='investment-remote-qa-') as folder:
        password = secrets.token_urlsafe(24)
        engine = Experiment(Path(folder)/'test.sqlite3')
        local_app, app = ExperimentApp(engine, password), ExperimentApp(engine, password, public=True)
        local, public = make_remote_server(local_app), make_remote_server(app)
        threads = [threading.Thread(target=s.run, daemon=True) for s in (local, public)]
        for thread in threads:
            thread.start()
        stop = threading.Event()
        worker = start_scheduler(engine, stop)
        tunnel = None
        try:
            tunnel = open_tunnel(f'http://127.0.0.1:{public.effective_port}', args.provider)
            origin = tunnel.wait_url()
            app.set_public_origin(origin)
            if args.browser_fixture:
                local_base=f'http://127.0.0.1:{local.effective_port}'
                status,auth=request(local_base,'/api/admin/login',{'password':password})
                assert status==200
                status,room=request(local_base,'/api/admin/create',{'mode':'bot','timing_profile':'quick'},auth['token'])
                assert status==200
                args.browser_fixture.parent.mkdir(parents=True,exist_ok=True)
                args.browser_fixture.write_text(json.dumps(dict(origin=origin,code=room['code'])),encoding='utf-8')
                print(json.dumps(dict(origin=origin,code=room['code'],synthetic_fixture=True)),flush=True)
                deadline=time.monotonic()+180
                done=args.browser_fixture.with_suffix('.done')
                while time.monotonic()<deadline and not done.exists():
                    time.sleep(.25)
                sessions=engine.sessions();rows=engine.records(sessions[0]['id'])
                print(json.dumps(dict(browser_signalled_done=done.exists(),saved_rows=len(rows),
                    human_rows=sum(not r['is_bot'] for r in rows))),flush=True)
                return
            diagnostic = None
            # New public hostnames can need time to propagate through DNS.
            for attempt in range(25):
                try:
                    diagnostic = request(origin, '/')
                    if diagnostic[0] == 200:
                        break
                except (OSError, urllib.error.URLError) as error:
                    diagnostic = str(error)
                time.sleep(1)
            else:
                raise RuntimeError(f'HTTPS tunnel did not become reachable: {origin} {str(diagnostic)[:500]}')
            local_base = f'http://127.0.0.1:{local.effective_port}'
            status, admin = request(local_base, '/api/admin/login', {'password': password})
            assert status == 200, (status, admin)
            status, room = request(local_base, '/api/admin/create', {'mode': 'bot'}, admin['token'])
            assert status == 200, (status, room)
            code = room['code']
            status, auth = request(origin, '/api/join', {'code': code, 'participant_label': 'REMOTE_QA'})
            assert status == 200, (status, auth)
            token = auth['token']
            assert request(origin, '/api/ready', {'code': code}, token)[0] == 200
            status, state = request(origin, '/api/state?code=' + code, token=token)
            assert status == 200 and state['phase'] == 'decision', (status, state)
            assert request(origin, '/api/choice', {'code': code, 'stage': 'practice',
                           'game': 0, 'turn': 1, 'choice': 0, 'rt': .001}, token)[0] == 200
            engine.tick(now=state['deadline'])
            status, result = request(origin, '/api/state?code=' + code, token=token)
            assert status == 200 and result['phase'] == 'result', (status, result)
            assert request(origin, '/api/stop', {'code': code}, token)[0] == 200
            status, sessions = request(local_base, '/api/admin/sessions', token=admin['token'])
            assert status == 200 and sessions[0]['rows'] == 8, (status, sessions)
            status, csv = request(local_base, '/api/admin/export?id=' + sessions[0]['id'], token=admin['token'])
            assert status == 200 and b'REMOTE_QA' in csv
            for path in ('/api/admin/login', '/api/admin/sessions', '/api/admin/export'):
                assert request(origin, path, token=admin['token'])[0] == 403
            for path in ('/server.py', '/experiment.sqlite3', '/.git/config'):
                assert request(origin, path)[0] == 404
            if os.environ.get('REMOTE_QA_ORIGIN_FILE'):
                Path(os.environ['REMOTE_QA_ORIGIN_FILE']).write_text(origin, encoding='utf-8')
                print('HTTPS UI fixture ready', flush=True)
                time.sleep(45)
            if os.environ.get('REMOTE_QA_FIXTURE_FILE'):
                fixture = Path(os.environ['REMOTE_QA_FIXTURE_FILE'])
                status, room = request(local_base, '/api/admin/create', {'mode': 'bot'}, admin['token'])
                assert status == 200
                fixture.write_text(json.dumps({'origin': origin, 'code': room['code']}), encoding='utf-8')
                print('HTTPS browser fixture ready', flush=True)
                deadline = time.monotonic() + 55
                while time.monotonic() < deadline and not fixture.with_suffix('.done').exists():
                    time.sleep(.2)
                assert fixture.with_suffix('.done').exists(), 'HTTPS browser check did not complete'
            print(json.dumps({'real_https_tunnel': True, 'join_ready_choice_result_stop': True,
                              'local_admin_csv': True, 'public_admin_denied': True,
                              'source_and_database_not_served': True, 'synthetic_rows': 8}), flush=True)
        finally:
            stop.set()
            worker.join(timeout=2)
            if tunnel:
                tunnel.close()
            for server in (public, local):
                close_remote_server(server)
            for thread in threads:
                thread.join(timeout=2)


if __name__ == '__main__':
    main()
