"""Local/LAN development server. Remote mode uses Waitress in remote.py."""
import argparse
import os
from pathlib import Path
from socketserver import ThreadingMixIn
import threading
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server as wsgi_server

from engine import Experiment
from webapp import ExperimentApp
from chimes import PhaseChimes
from runtime_config import read_support_rules,read_profile_bundle
from storage import safe_target


def data_path():
    root = Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'.local/share')))
    return root/'RepeatedInvestmentExperiment'/'experiment.sqlite3'


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *_):
        pass  # Never log participant tokens, request bodies or research data.


class ThreadedServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def make_server(engine, password, host='127.0.0.1', port=8502):
    return wsgi_server(host, port, ExperimentApp(engine, password), ThreadedServer, QuietHandler)


def start_scheduler(engine, stop, enable_chimes=True):
    cues=PhaseChimes(engine) if enable_chimes else None
    def scheduler():
        while not stop.wait(.25):
            try:
                engine.tick()
                if cues is not None:cues.poll()
            except Exception:
                print('進行処理でエラーが発生しました。ホスト側の確認が必要です。', flush=True)
    worker = threading.Thread(target=scheduler, daemon=True)
    worker.start()
    return worker


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8502)
    parser.add_argument('--db', default=str(data_path()))
    args = parser.parse_args()
    password = os.environ.get('EXPERIMENT_ADMIN_PASSWORD', '')
    if len(password) < 12:
        parser.error('EXPERIMENT_ADMIN_PASSWORD に12文字以上の管理者パスワードを設定してください。')
    target=os.environ.get('EXPERIMENT_DATABASE_URL',args.db)
    engine = Experiment(target,profile_bundle=read_profile_bundle(),support_rules=read_support_rules())
    server = make_server(engine, password, args.host, args.port)
    engine.interrupt_running_after_restart()
    stop = threading.Event()
    worker = start_scheduler(engine, stop)
    print(f'実験開発サーバー: http://{args.host}:{args.port}  保存先: {safe_target(target)}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        worker.join(timeout=2)
        server.server_close()


if __name__ == '__main__':
    main()
