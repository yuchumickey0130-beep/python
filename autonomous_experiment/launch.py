"""Interactive launcher shared by Windows .cmd and direct Python invocation."""
import argparse
import getpass
import os
from pathlib import Path
import sys
import subprocess


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--lan',action='store_true')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--remote',action='store_true')
    parser.add_argument('--remote-ssh',action='store_true')
    parser.add_argument('--setup-remote',action='store_true')
    parser.add_argument('--streamlit',action='store_true')
    args=parser.parse_args()
    if sys.version_info<(3,10):
        raise SystemExit('Python 3.10以上が必要です。')
    print(f'Python: {sys.executable}',flush=True)
    if args.setup_remote or os.environ.get('EXPERIMENT_SETUP_REMOTE')=='1':
        from remote import setup
        setup()
        return
    if args.check or os.environ.get('EXPERIMENT_CHECK')=='1':
        print('実行環境を確認しました。サーバーはまだ起動していません。',flush=True)
        return
    password=getpass.getpass('管理者パスワードを設定してください（12文字以上）: ')
    if len(password)<12:
        raise SystemExit('パスワードは12文字以上にしてください。')
    if args.streamlit or os.environ.get('EXPERIMENT_STREAMLIT')=='1':
        import importlib.util
        env=os.environ.copy();env['EXPERIMENT_ADMIN_PASSWORD']=password
        bundled=Path(__file__).parent/'tools'/'streamlit-python'
        if importlib.util.find_spec('streamlit') is None:
            if not (bundled/'streamlit').is_dir():
                raise RuntimeError('Streamlitを導入するか、Streamlit Community Cloudでstreamlit_app.pyを起動してください。')
            env['PYTHONPATH']=str(bundled)+os.pathsep+env.get('PYTHONPATH','')
        subprocess.run([sys.executable,'-m','streamlit','run',str(Path(__file__).with_name('streamlit_app.py')),
                        '--server.headless=true'],env=env,check=True)
        return
    if args.remote_ssh or os.environ.get('EXPERIMENT_REMOTE_SSH')=='1':
        from remote import run
        run(password, provider='localhost-run')
        return
    if args.remote or os.environ.get('EXPERIMENT_REMOTE')=='1':
        from remote import run
        run(password)
        return
    os.environ['EXPERIMENT_ADMIN_PASSWORD']=password
    host='0.0.0.0' if args.lan or os.environ.get('EXPERIMENT_LAN')=='1' else '127.0.0.1'
    sys.argv=[str(Path(__file__).with_name('server.py')),'--host',host,'--port','8502']
    from server import main as serve
    print('ブラウザで http://127.0.0.1:8502/ を開いてください。停止はこの画面でCtrl+Cです。',flush=True)
    try:
        serve()
    finally:
        os.environ.pop('EXPERIMENT_ADMIN_PASSWORD',None)


if __name__=='__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
