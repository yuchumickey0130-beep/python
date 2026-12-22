# Streamlit Community Cloudで実験する

2026年12月16日の本人指定：参加者用リンクは公開し、管理者パスワードだけをSecretsに保存する。コードは公開GitHub、実験記録はアプリ側のSQLiteへ保存する。Cloudflareは使わない。

**公開済みURL**： [https://kiyonoexperiment.streamlit.app/](https://kiyonoexperiment.streamlit.app/)。同日、公開設定オン・参加者ログイン画面・管理者パスワード欄の表示を確認した。日々の利用はこのURLから行い、初回公開の操作を繰り返す必要はない。

## 初回の公開

1. [Streamlit Community Cloud](https://share.streamlit.io/)へ、以前使ったアカウントでログインし、アプリを作成する。
2. 次を指定する。

| 項目 | 設定 |
| --- | --- |
| Repository | `yuchumickey0130-beep/python` |
| Branch | `feature/streamlit-secrets-20261216` |
| Main file path | `autonomous_experiment/streamlit_app.py` |
| Python | Advanced settingsで3.12を選択 |

3. Advanced settingsのSecrets欄に、次の形式で自分だけが知る12文字以上のパスワードを入力する。例の文言は自分のパスワードへ置き換える。

```toml
ADMIN_PASSWORD = "ここを自分の12文字以上のパスワードへ置換"
```

4. Deployを押す。発行される `https://（アプリ名）.streamlit.app/` が参加者へ渡すURL。同じアプリを使う限り、起動ごとに別のトンネルURLを発行する必要はない。

SecretsはGitへコミットしない。この値はサーバー内で読み、参加者へ配信するHTML/JavaScriptには埋め込まない。以前のアプリと取り違えないよう、Main file pathまで確認する。

## 実験の実施と回収

- 同じURLの「研究担当者の管理画面」を開き、Secretsに設定したパスワードでログインする。
- 最初は「動作確認 人間1名とBot7体」＋「動作確認：判断５秒・結果５秒・休憩５秒」で試す。今回の本番は「人間8名」＋「今回の本番：判断20秒・結果15秒」を選び、新しい参加コードを作る。長時間60秒も別の選択肢として残す。既に作成済みの回の締切は変わらない。
- 参加者へURL・参加コード・研究用IDを渡す。参加者側のソフト導入や共通LANへの接続は不要。
- 全員の準備完了後は自動進行。練習３ターン、本番16ターン×３ゲーム。ゲーム間は最低120秒の休憩と全員の準備確認を待つ。毎ターンの管理者操作は不要。
- 管理者はログアウトでき、後で同じURLへログインして「一覧を更新」→対象回のCSVを取得する。参加者の中止操作は全員の当該実験回を止め、記録を保持する。
- Cloudのホストは研究室PCではないため、ホストPCの合図音は表示しない。必要なら会場側で別途合図する。

**記録の回収**：Community Cloudのローカル保存は再起動等で維持される保証がない。各実験の終了後にCSVをダウンロードして研究用フォルダへ保管する。クラウド側を唯一の長期保管先にしない。実験中のReboot・再デプロイは避ける。DB・CSVは公開GitHubへ送らない。

Community Cloudへのデプロイとログイン入口の表示は確認済み。最初は管理者ログイン→５秒Bot回を作成→スマホのWi-Fiを切って参加→準備完了・回答→CSV取得までを確認する。実機スマホからの参加・Cloudでのゲーム進行・CSVの実回収は未確認。支援機能、実データ由来Botはこの版には含まない。

2026年12月22日更新：新しく作成した参加コードでは、１〜３位が3,000円・1,500円・1,000円、４位は０円、５〜８位は当該ゲームの投資回数×最終順位×10円の架空の罰金となる。同順位には同じ条件を適用し、実際の金銭授受はない。最大は16回投資して８位の1,280円。各ゲームの結果画面から休憩中・実験終了後まで想定額と計算式を確認できる。管理画面は準備完了人数と確認待ちIDを５秒ごとに更新する。ゲーム間は最低休憩時間と全員の準備確認を待つ。旧版で作成した回へ新しい報酬・罰金条件を後付けしないため、今回の実験には更新後に新しい参加コードを作る。

## この研究室PCで先に画面を確認する場合

```powershell
Set-Location -LiteralPath "C:\Users\yutsu\OneDrive\ドキュメント\ChatGPT\反復投資実験\code\python-autonomous\autonomous_experiment"
.\start.cmd -Streamlit
```

起動時のパスワード入力は画面に表示されない。ここで表示されるlocalhostはこのPCでの確認用で、Community Cloudの参加用URLではない。このPCでは依存物を導入済み。別環境では同フォルダのrequirements.txtから導入する。

ローカルStreamlit版の記録は一時フォルダ内 `RepeatedInvestmentStreamlit/experiment.sqlite3`。従来のLocalAppDataの実験DBとは別で、自動移行しない。既存データは元のアプリから回収する。

公式資料：[Secretsの管理](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)、[アプリのデプロイ](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)、[ローカルファイルの保存について](https://docs.streamlit.io/develop/concepts/connections/connecting-to-data)。
