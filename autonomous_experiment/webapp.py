"""Shared HTTP application for the local console and participant-only tunnel."""
from http import HTTPStatus
import json
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit


class ExperimentApp:
    def __init__(self, engine, password, public=False, require_durable_followup=False):
        self.engine = engine
        self.password = password
        self.public = public
        self.require_durable_followup = require_durable_followup
        self.public_origin = None
        self.admin_tokens = {}
        self.login_failures = []
        self.followup_login_failures = []
        self.lock = threading.Lock()
        self.page = Path(__file__).with_name('index.html').read_bytes()
        if public:
            self.page = self.page.replace(b'<details id="admin-details">',
                                          b'<details id="admin-details" hidden>')

    def set_public_origin(self, origin):
        parsed = urlsplit(origin)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or
                parsed.password or parsed.path or parsed.query or parsed.fragment or
                parsed.port not in (None, 443)):
            raise ValueError('外部接続先にはHTTPSのオリジンを指定してください。')
        self.public_origin = origin

    @staticmethod
    def token(env):
        value = env.get('HTTP_AUTHORIZATION', '')
        return value[7:] if value.startswith('Bearer ') else ''

    def admin(self, env):
        with self.lock:
            valid = self.admin_tokens.get(self.token(env), 0) > time.time()
        if not valid:
            raise PermissionError('管理者としてログインしてください。')

    def dispatch(self, env):
        method, path = env['REQUEST_METHOD'], env.get('PATH_INFO', '/')
        host = env.get('HTTP_HOST', '')
        if self.public:
            if not self.public_origin:
                return 503, {'error': '外部接続の準備中です。'}
            if host != urlsplit(self.public_origin).netloc:
                raise PermissionError('接続先を確認できません。')
            # This listener never authenticates or exports, even with a valid token.
            if path.startswith('/api/admin/'):
                raise PermissionError('管理画面はホストPCで開いてください。')
        expected_origin = self.public_origin if self.public else 'http://' + host
        if method == 'POST':
            origin = env.get('HTTP_ORIGIN')
            if (origin and origin != expected_origin) or env.get('HTTP_SEC_FETCH_SITE') == 'cross-site':
                raise PermissionError('接続元を確認できません。')
            if env.get('CONTENT_TYPE', '').split(';')[0] != 'application/json':
                raise ValueError('JSON形式で送信してください。')
            size = int(env.get('CONTENT_LENGTH') or 0)
            if not 0 < size <= 8192:
                raise ValueError('送信サイズが範囲外です。')
            data = json.loads(env['wsgi.input'].read(size))
            if not isinstance(data, dict):
                raise ValueError('送信形式を確認してください。')
            return self.post(path, data, env)
        if method not in ('GET', 'HEAD'):
            return 405, {'error': 'この送信方法は利用できません。'}
        params = parse_qs(env.get('QUERY_STRING', ''))
        if path == '/':
            return 200, self.page, 'text/html; charset=utf-8'
        if path == '/followup_ui.js':
            return 200,Path(__file__).with_name('followup_ui.js').read_bytes(),'application/javascript; charset=utf-8'
        if path == '/api/state':
            return 200, self.engine.view(params.get('code', [''])[0].upper(), self.token(env))
        if path == '/api/admin/sessions':
            self.admin(env)
            return 200, self.engine.sessions()
        if path == '/api/admin/protocol/entries':
            self.admin(env)
            return 200,self.engine.protocol_entries()
        if path == '/api/admin/followup/invitations':
            self.admin(env)
            return 200,self.engine.followup_invitations(params.get('study',['support-20270115'])[0])
        if path == '/api/followup/meta':
            return 200,self.engine.followup_meta(params.get('study',[''])[0])
        if path == '/api/followup/common/meta':
            if self.require_durable_followup and not self.engine.database_url:
                return 200,dict(enabled=False)
            return 200,self.engine.common_followup_meta()
        if path == '/api/admin/export':
            self.admin(env)
            return 200, self.engine.export_csv(params.get('id', [''])[0]), 'text/csv; charset=utf-8'
        return 404, {'error': '見つかりません。'}

    def post(self, path, data, env):
        engine, token = self.engine, self.token(env)
        if path == '/api/admin/login':
            with self.lock:
                now = time.monotonic()
                self.login_failures = [t for t in self.login_failures if t > now - 60]
                if len(self.login_failures) >= 10:
                    return 429, {'error': 'しばらく待ってからログインしてください。'}
                given = data.get('password', '')
                if not isinstance(given, str) or not secrets.compare_digest(given.encode(), self.password.encode()):
                    self.login_failures.append(now)
                    raise PermissionError('管理者の認証情報を確認してください。')
                self.admin_tokens = {t: expiry for t, expiry in self.admin_tokens.items() if expiry > time.time()}
                token = secrets.token_urlsafe(32)
                self.admin_tokens[token] = time.time() + 8 * 3600
            return 200, {'token': token}
        if path.startswith('/api/admin/'):
            self.admin(env)
        if path == '/api/admin/logout':
            with self.lock:
                self.admin_tokens.pop(token,None)
            return 200, {'ok':True}
        if path == '/api/admin/create':
            return 200, {'code': engine.create(data.get('mode', 'human'), data.get('rt_feedback', False),
                timing_profile=data.get('timing_profile'),
                sound_notifications=data.get('sound_notifications',False))}
        if path == '/api/admin/followup/create':
            if self.require_durable_followup and not engine.database_url:
                raise ValueError('支援試用の案内リンクは、外部の非公開データベースを設定してから作成してください。')
            return 200,engine.create_followup_study()
        if path == '/api/admin/protocol/create':
            if self.require_durable_followup and not engine.database_url:raise ValueError('外部の保存先を設定してください。')
            return 200,engine.create_protocol_entry(data.get('kind'),data.get('fine_enabled'),data.get('is_test',False))
        if path == '/api/admin/stop':
            engine.stop(data['code'], administrator=True)
        elif path == '/api/join':
            return 200, {'token': engine.join(data.get('code', '').upper(), data.get('participant_label'))}
        elif path == '/api/followup/start':
            return 200,engine.start_followup(data.get('study',''),data.get('invite',''),data.get('participant_label',''),None,researcher_managed=True)
        elif path in ('/api/followup/common/start','/api/protocol/start'):
            if self.require_durable_followup and not engine.database_url:
                raise ValueError('支援試用の記録保存先を確認してください。')
            with self.lock:
                now=time.monotonic()
                self.followup_login_failures=[t for t in self.followup_login_failures if t>now-60]
                if len(self.followup_login_failures)>=20:
                    return 429,{'error':'しばらく待ってからログインしてください。'}
            try:
                result=engine.start_protocol(data.get('entry_code',''),data.get('participant_label','')) if path=='/api/protocol/start' else engine.start_common_followup(data.get('participant_label',''),None,researcher_managed=True)
            except ValueError:
                with self.lock:self.followup_login_failures.append(time.monotonic())
                raise
            return 200,result
        elif path == '/api/followup/test-reset':
            return 200,engine.reset_test_session(data['code'],token)
        elif path == '/api/followup/setup':
            engine.save_setup(data['code'],token,data['step'],data['answers'])
        elif path == '/api/followup/begin':
            engine.begin_followup_stage(data['code'],token,data.get('step'))
        elif path == '/api/followup/settings':
            engine.update_support_settings(data['code'],token,data['settings'])
        elif path == '/api/followup/goal':
            engine.update_support_goal(data['code'],token,data['goal'])
        elif path == '/api/followup/presence':
            engine.presence(data['code'],token,resume=data.get('resume') is True,pause=data.get('pause') is True)
        elif path == '/api/followup/survey-confirm':
            engine.acknowledge_external_survey(data['code'],token,data.get('kind'),bypass=data.get('bypass') is True)
        elif path == '/api/stop':
            engine.stop(data['code'], token=token)
        elif path == '/api/ready':
            engine.ready(data['code'], token)
        elif path == '/api/choice':
            return 200, {'ok': engine.submit(data['code'], token, data['game'], data['turn'],
                                               data['stage'], data['choice'], data['rt'])}
        elif path == '/api/tentative':
            return 200, {'ok': engine.tentative(data['code'], token, data['game'], data['turn'],
                                               data['stage'], data['choice'], data['rt'])}
        elif path == '/api/confirm':
            engine.confirm_result(data['code'], token, data['game'], data['turn'], data['stage'], data['ct'])
        elif path == '/api/game-summary/next':
            engine.leave_game_summary(data['code'], token, data['game'])
        else:
            return 404, {'error': '見つかりません。'}
        return 200, {'ok': True}

    def __call__(self, env, start_response):
        try:
            result = self.dispatch(env)
        except PermissionError as error:
            result = 403, {'error': str(error)}
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            result = 400, {'error': str(error)}
        except Exception:
            result = 500, {'error': 'サーバー側で処理できませんでした。担当者にお知らせください。'}
        status, payload, *kinds = result
        kind = kinds[0] if kinds else 'application/json; charset=utf-8'
        raw = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers = [('Content-Type', kind), ('Content-Length', str(len(raw))),
                   ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'),
                   ('Referrer-Policy', 'no-referrer'), ('X-Frame-Options', 'DENY'),
                   ('Content-Security-Policy', "frame-ancestors 'none'; object-src 'none'; base-uri 'none'")]
        start_response(f'{status} {HTTPStatus(status).phrase}', headers)
        return [] if env['REQUEST_METHOD'] == 'HEAD' else [raw]
