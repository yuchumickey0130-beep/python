"""Temporary cross-network participant access; administration stays on loopback."""
import hashlib
import json
import os
from pathlib import Path
import platform
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from engine import Experiment
from server import data_path, start_scheduler
from webapp import ExperimentApp

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT/'tools'
DEPENDENCIES = TOOLS/'remote-python'
URL_PATTERN = re.compile(r'https://[a-z0-9-]+\.trycloudflare\.com\b')


def dependency_path():
    if str(DEPENDENCIES) not in sys.path:
        sys.path.insert(0, str(DEPENDENCIES))


def cloudflared_path():
    configured = os.environ.get('EXPERIMENT_CLOUDFLARED')
    if configured:
        path = Path(configured).resolve()
        if not path.is_file():
            raise RuntimeError('EXPERIMENT_CLOUDFLAREDの実行ファイルが見つかりません。')
        return str(path)
    local = TOOLS/'cloudflared.exe'
    return str(local) if local.is_file() else shutil.which('cloudflared')


def setup():
    """Install into the ignored project tools folder; never change system Python."""
    TOOLS.mkdir(exist_ok=True)
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check',
                    '--only-binary=:all:', '--require-hashes', '--upgrade',
                    '--target', str(DEPENDENCIES), '-r', str(ROOT/'requirements-remote.txt')], check=True)
    if not cloudflared_path():
        if os.name != 'nt' or platform.machine().lower() not in ('amd64', 'x86_64'):
            raise RuntimeError('この自動セットアップはWindows 64bit用です。公式cloudflaredを導入してください。')
        request = urllib.request.Request('https://api.github.com/repos/cloudflare/cloudflared/releases/latest',
                                         headers={'User-Agent': 'RepeatedInvestmentExperiment-setup'})
        with urllib.request.urlopen(request, timeout=30) as response:
            release = json.load(response)
        asset = next(a for a in release['assets'] if a['name'] == 'cloudflared-windows-amd64.exe')
        digest = asset.get('digest', '')
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', digest):
            raise RuntimeError('公式配布のSHA256を取得できません。ダウンロードを中止しました。')
        url = asset['browser_download_url']
        if not url.startswith('https://github.com/cloudflare/cloudflared/releases/download/'):
            raise RuntimeError('公式配布元を確認できません。')
        target = TOOLS/'cloudflared.exe'
        temporary = TOOLS/'cloudflared.download'
        try:
            with urllib.request.urlopen(url, timeout=60) as response, temporary.open('wb') as output:
                shutil.copyfileobj(response, output)
            with temporary.open('rb') as downloaded:
                digest_check = hashlib.sha256()
                for chunk in iter(lambda: downloaded.read(1024 * 1024), b''):
                    digest_check.update(chunk)
            actual = digest_check.hexdigest()
            if actual != digest.removeprefix('sha256:'):
                raise RuntimeError('ダウンロードのSHA256が一致しません。')
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        print(f'cloudflared {release["tag_name"]}を検証して配置しました。', flush=True)
    dependency_path()
    import waitress  # noqa: F401
    subprocess.run([cloudflared_path(), '--version'], check=True)
    print('外部接続の準備ができました。次に start.cmd -Remote を実行してください。', flush=True)


class Tunnel:
    url_pattern = URL_PATTERN

    def __init__(self, executable, target):
        self.folder = tempfile.TemporaryDirectory(prefix='investment-tunnel-')
        config = Path(self.folder.name)/'config.yml'
        config.write_text('{}\n', encoding='utf-8')
        command = [executable, '--config', str(config), '--no-autoupdate', 'tunnel',
                   '--url', target, '--protocol', 'http2', '--metrics', '127.0.0.1:0']
        self._start(command)

    def _start(self, command):
        self.output = queue.Queue()
        self.tail = []
        self.process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL,
                                        text=True, encoding='utf-8', errors='replace',
                                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for line in self.process.stdout:
            self.output.put(line.rstrip())

    def origin_from_line(self, line):
        match = self.url_pattern.search(line)
        # Error diagnostics also contain https://api.trycloudflare.com/tunnel.
        # That is a control API, never a participant URL.
        if match and match[0] not in ('https://api.trycloudflare.com', 'https://www.trycloudflare.com'):
            return match[0]
        return None

    def wait_url(self, timeout=60):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                line = self.output.get(timeout=.2)
                self.tail = (self.tail + [line])[-8:]
                origin = self.origin_from_line(line)
                if origin:
                    return origin
            except queue.Empty:
                if self.process.poll() is not None:
                    break
        if any('status 429' in line for line in self.tail):
            raise RuntimeError('CloudflareがURL発行を制限しています（429）。時間を空けて再実行してください。'
                               '外部接続はまだ開始していません。')
        raise RuntimeError('外部接続を開始できませんでした。\n' + '\n'.join(line[:500] for line in self.tail))

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self.reader.join(timeout=2)
        self.process.stdout.close()
        if self.folder:
            self.folder.cleanup()


def make_remote_server(app, port=0):
    dependency_path()
    try:
        from waitress import create_server
    except ImportError as error:
        raise RuntimeError('先に start.cmd -SetupRemote を実行してください。') from error
    # Proxy headers are not trusted. Public origin/Host are checked by the app itself.
    return create_server(app, host='127.0.0.1', port=port, threads=8,
                         max_request_body_size=8192, max_request_header_size=16384,
                         channel_timeout=30, connection_limit=128,
                         asyncore_loop_timeout=.1, map={})


def close_remote_server(server):
    from waitress import wasyncore
    server.task_dispatcher.shutdown(timeout=2)
    wasyncore.close_all(server._map)


def open_tunnel(target, provider='cloudflare'):
    if provider == 'localhost-run':
        from ssh_tunnel import SshTunnel
        return SshTunnel(target)
    if provider != 'cloudflare':
        raise ValueError('未対応の接続サービスです。')
    executable = cloudflared_path()
    if not executable:
        raise RuntimeError('先に start.cmd -SetupRemote を実行してください。')
    return Tunnel(executable, target)


def run(password, db=None, admin_port=8502, provider='cloudflare'):
    engine = Experiment(db or data_path())
    local = external = tunnel = worker = None
    threads = []
    stop = threading.Event()
    try:
        # Bind before changing any existing sessions. A running old server must not be disturbed.
        local = make_remote_server(ExperimentApp(engine, password), admin_port)
        public_app = ExperimentApp(engine, password, public=True)
        external = make_remote_server(public_app)
        engine.interrupt_running_after_restart()
        worker = start_scheduler(engine, stop)
        for server in (local, external):
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            threads.append(thread)
        print(f'管理者用（このPCだけ）: http://127.0.0.1:{local.effective_port}/', flush=True)
        print(f'記録保存先: {engine.path}', flush=True)
        print(f'外部接続を開始しています（{provider}）…', flush=True)
        tunnel = open_tunnel(f'http://127.0.0.1:{external.effective_port}', provider)
        origin = tunnel.wait_url()
        public_app.set_public_origin(origin)
        print(f'参加者用（別ネットワークから接続可）: {origin}/', flush=True)
        print('参加者には上のHTTPS URLと、管理画面で作る参加コード・参加者IDを渡してください。', flush=True)
        print('この画面とPCは起動したままにしてください。停止はCtrl+Cです。', flush=True)
        while not stop.wait(.5):
            # Drain diagnostics without exposing request data or growing memory indefinitely.
            while not tunnel.output.empty():
                line = tunnel.output.get_nowait()
                updated_origin = tunnel.origin_from_line(line)
                if updated_origin and updated_origin != origin:
                    raise RuntimeError('外部URLが変更されました。記録を保持して中断します。再起動して新しい回を用意してください。')
                tunnel.tail = (tunnel.tail + [line])[-8:]
            if tunnel.process.poll() is not None:
                raise RuntimeError('外部接続が終了しました。進行中の実験を中断し、記録を保持します。')
            if any(not thread.is_alive() for thread in threads):
                raise RuntimeError('サーバーが終了しました。記録を保持して停止します。')
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        if worker:
            worker.join(timeout=2)
            engine.interrupt_running_after_restart()
        if tunnel:
            tunnel.close()
        for server in (external, local):
            if server:
                close_remote_server(server)
        for thread in threads:
            thread.join(timeout=2)
