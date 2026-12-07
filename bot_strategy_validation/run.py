"""Command-line entry point. No server, account or third-party package required."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

if sys.version_info < (3,10):
    raise SystemExit('Python 3.10以上で実行してください。')

from simulation import ROOT, write_experiment


def main():
    parser = argparse.ArgumentParser(description='Claude初回8戦略の全Bot実験（16ターン×3ゲーム）')
    parser.add_argument('--seed', type=int, default=20261207)
    parser.add_argument('--replicates', type=int, default=1)
    parser.add_argument('--out', type=Path, help='新しく作る保存フォルダ。既存フォルダは上書きしません。')
    args = parser.parse_args()
    if args.replicates < 1:
        parser.error('--replicates は1以上にしてください。')
    japan_time = datetime.now(timezone(timedelta(hours=9)))
    output = args.out or ROOT/'outputs'/f'{japan_time:%Y%m%d_%H%M%S_%f}_seed{args.seed}'
    try:
        manifest = write_experiment(output, args.seed, args.replicates)
    except (OSError, ValueError) as error:
        parser.exit(1, str(error)+'\n')
    print(f'完了: 8体 × 16ターン × 3ゲーム × {args.replicates}反復')
    print(f'観測ログ: {manifest["observation_rows"]:,}行')
    print(f'保存先: {output.resolve()}')
    print('分析用: observations.csv')
    print('答え合わせ用: answer_key（戦略・内部状態・真の投資確率等）')
    print('これはデータ生成の完了です。予測モデルの学習・評価はまだ行っていません。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
