"""Local/LAN development server; no third-party dependency required."""
import argparse
import json
import os
from pathlib import Path
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

from engine import Experiment


def make_server(engine, password, host='127.0.0.1', port=8502):
    admin_tokens = {}
    lock = threading.Lock()
    page = (Path(__file__).parent/'index.html').read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            # Do not put participant tokens, request bodies or research data in access logs.
            pass

        def send(self, status, payload, kind='application/json; charset=utf-8'):
            raw = payload if isinstance(payload,bytes) else json.dumps(payload,ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type',kind)
            self.send_header('Content-Length',str(len(raw)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Referrer-Policy','no-referrer')
            self.end_headers()
            self.wfile.write(raw)

        def token(self):
            auth=self.headers.get('Authorization','')
            return auth[7:] if auth.startswith('Bearer ') else ''

        def admin(self):
            with lock:
                valid=admin_tokens.get(self.token(),0)>time.time()
            if not valid: raise PermissionError('管理者としてログインしてください。')

        def do_GET(self):
            try:
                parsed=urlsplit(self.path); params=parse_qs(parsed.query)
                if parsed.path=='/':
                    self.send(200,page,'text/html; charset=utf-8')
                elif parsed.path=='/api/state':
                    self.send(200,engine.view(params.get('code',[''])[0].upper(),self.token()))
                elif parsed.path=='/api/admin/sessions':
                    self.admin(); self.send(200,engine.sessions())
                elif parsed.path=='/api/admin/export':
                    self.admin(); self.send(200,engine.export_csv(params.get('id',[''])[0]),'text/csv; charset=utf-8')
                else: self.send(404,{'error':'見つかりません。'})
            except PermissionError as e: self.send(403,{'error':str(e)})
            except ValueError as e: self.send(400,{'error':str(e)})
            except Exception: self.send(500,{'error':'サーバー側で処理できませんでした。担当者にお知らせください。'})

        def do_POST(self):
            try:
                # Browser requests from a different origin must not mutate the experiment.
                origin=self.headers.get('Origin')
                if origin and origin != 'http://'+self.headers.get('Host',''):
                    raise PermissionError('接続元を確認できません。')
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=8192: raise ValueError('送信サイズが範囲外です。')
                data=json.loads(self.rfile.read(size))
                path=urlsplit(self.path).path
                if path=='/api/admin/login':
                    given=data.get('password','')
                    if not isinstance(given,str) or not secrets.compare_digest(given.encode(),password.encode()):
                        time.sleep(.15)
                        raise PermissionError('管理者の認証情報を確認してください。')
                    token=secrets.token_urlsafe(32)
                    with lock: admin_tokens[token]=time.time()+8*3600
                    self.send(200,{'token':token})
                elif path=='/api/admin/create':
                    self.admin()
                    code=engine.create(data.get('mode','human'),data.get('rt_feedback',False))
                    self.send(200,{'code':code})
                elif path=='/api/admin/stop':
                    self.admin()
                    engine.stop(data['code'],administrator=True)
                    self.send(200,{'ok':True})
                elif path=='/api/join':
                    self.send(200,{'token':engine.join(data.get('code','').upper(),data.get('participant_label'))})
                elif path=='/api/stop':
                    engine.stop(data['code'],token=self.token())
                    self.send(200,{'ok':True})
                elif path=='/api/ready':
                    engine.ready(data['code'],self.token()); self.send(200,{'ok':True})
                elif path=='/api/choice':
                    ok=engine.submit(data['code'],self.token(),data['game'],data['turn'],data['stage'],data['choice'],data['rt'])
                    self.send(200,{'ok':ok})
                elif path=='/api/confirm':
                    engine.confirm_result(data['code'],self.token(),data['game'],data['turn'],data['stage'],data['ct'])
                    self.send(200,{'ok':True})
                else: self.send(404,{'error':'見つかりません。'})
            except PermissionError as e: self.send(403,{'error':str(e)})
            except (ValueError,KeyError,TypeError) as e: self.send(400,{'error':str(e)})
            except Exception: self.send(500,{'error':'サーバー側で処理できませんでした。担当者にお知らせください。'})

    server=ThreadingHTTPServer((host,port),Handler)
    server.daemon_threads=True
    return server


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8502)
    data_home=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.local/share')))/'RepeatedInvestmentExperiment'
    parser.add_argument('--db',default=str(data_home/'experiment.sqlite3'))
    args=parser.parse_args()
    password=os.environ.get('EXPERIMENT_ADMIN_PASSWORD','')
    if len(password)<12:
        parser.error('EXPERIMENT_ADMIN_PASSWORD に12文字以上の管理者パスワードを設定してください。')
    engine=Experiment(args.db)
    engine.interrupt_running_after_restart()
    server=make_server(engine,password,args.host,args.port)
    stop=threading.Event()

    def scheduler():
        while not stop.wait(.25):
            try: engine.tick()
            except Exception:
                # Keep the worker alive; transactions roll back without partially applying outcomes.
                print('進行処理でエラーが発生しました。ホスト側の確認が必要です。',flush=True)

    worker=threading.Thread(target=scheduler,daemon=True)
    worker.start()
    print(f'実験開発サーバー: http://{args.host}:{args.port}  保存先: {engine.path}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        stop.set(); worker.join(timeout=2); server.server_close()


if __name__=='__main__': main()
