"""Interactive launcher shared by Windows .cmd and direct Python invocation."""
import argparse
import getpass
import os
from pathlib import Path
import sys


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--lan',action='store_true')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    if sys.version_info<(3,10):
        raise SystemExit('Python 3.10以上が必要です。')
    print(f'Python: {sys.executable}',flush=True)
    if args.check or os.environ.get('EXPERIMENT_CHECK')=='1':
        print('実行環境を確認しました。サーバーはまだ起動していません。',flush=True)
        return
    password=getpass.getpass('管理者パスワードを設定してください（12文字以上）: ')
    if len(password)<12:
        raise SystemExit('パスワードは12文字以上にしてください。')
    os.environ['EXPERIMENT_ADMIN_PASSWORD']=password
    host='0.0.0.0' if args.lan or os.environ.get('EXPERIMENT_LAN')=='1' else '127.0.0.1'
    sys.argv=[str(Path(__file__).with_name('server.py')),'--host',host,'--port','8502']
    from server import main as serve
    print('ブラウザで http://127.0.0.1:8502/ を開いてください。停止はこの画面でCtrl+Cです。',flush=True)
    try:
        serve()
    finally:
        os.environ.pop('EXPERIMENT_ADMIN_PASSWORD',None)


if __name__=='__main__': main()
