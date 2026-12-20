# Tasks

この変更はコードを変更しない。タスクは、書き起こした仕様が現行の挙動と一致していることを確かめ、確認の結果を記録する作業である。テスト環境の構築・実行は、README・`tests/python-command.mjs` のとおり（`python3 -m unittest discover -s tests`、`npm run test:e2e`）。

## 1. 準備

- [x] 1.1 既存の単体テストを実行して現在の状態を記録する。`python3 -m unittest discover -s tests` の結果（成功・失敗の件数）を `design.md` 末尾の「確認の記録」に書き、失敗があれば原因を併記する
- [x] 1.2 `openspec validate baseline-existing-specs --strict` を実行し、エラー・警告が無いことを確認する（要件の説明の長さ 500 文字以内、各要件に場面があること）

## 2. download-api の突き合わせ

- [x] 2.1 全要件を `tests/test_api.py` の各テストと対応づけ、対応するテストが無い要件を「確認の記録」に一覧する（例: `namefield` の展開、`/schedule` の一覧、`count` の検証）
- [x] 2.2 テストが無い要件のうち、検証サーバ（`ssh ubuntu@192.168.3.240`）で起動した API に `curl` で送って、HTTP ステータスと応答の JSON が仕様どおりであることを確認し、結果を記録する。誤りがあれば `specs/download-api/spec.md` を直す

## 3. job-processing の突き合わせ

- [x] 3.1 全要件を `tests/test_worker.py`・`test_worker_runtime.py`・`test_dispatcher.py`・`test_dispatch_loop.py` と対応づけ、テストが無い要件（待機時間の倍増、停止時の猶予、`INPROGRESS_STALE` など）を記録する
- [x] 3.2 テストが無い要件は、`workerServer/src/` のコードを再度読み、定数・既定値・条件が仕様の記述と一致することを確認する（既定値は `RETRY_COUNT`=5、`LEASE_TTL`=60、`HEARTBEAT_INTERVAL`=10、`STOP_GRACE`=20、`DISPATCH_SCAN_INTERVAL`=30、`INPROGRESS_STALE`=21600、`REDIS_TTL`=604800）。結果を記録する

## 4. cookie-profiles と login-browser の突き合わせ

- [x] 4.1 `cookie-profiles` の全要件を `tests/test_cookies.py`・`test_api.py` と対応づけ、テストが無い要件を記録する
- [x] 4.2 `login-browser` の全要件を `tests/test_browser.py`・`tests/e2e/browser-server.spec.ts` と対応づけ、テストが無い要件を記録する。テストが無い HTTP の入口（`DELETE /profiles/{name}` の 400 / 404 / 409 など）は、`browserServer` をローカルで起動して `curl` で確認する
- [x] 4.3 `npm run test:e2e` を実行し、結果を記録する（Playwright のブラウザ導入が必要。導入できない場合はその旨を記録する）

## 5. ytdlp-self-update と deployment-topology の突き合わせ

- [x] 5.1 `ytdlp-self-update` の全要件を `tests/test_updater.py`・`test_updater_asset.py` と対応づけ、テストが無い要件（確認の頻度、`KEEP_VERSIONS`、`check_update` の間隔）を記録し、`updater.py` のコードと突き合わせる
- [x] 5.2 `deployment-topology` の記述を、3 つの `docker-compose*.yml` と `nginx/` から再確認する。`docker compose -f <ファイル> config` で構文が通ることと、サービス・公開ポート・ボリュームの一覧が仕様と一致することを、3 ファイルすべてで確認する
- [x] 5.3 検証サーバで、基本構成（`docker-compose.yml`）を起動し、`curl -s -o /dev/null -w "%{http_code}\n" http://<IP>:5000/download` が 405、`GET /auth/profiles` が `[]` を返すこと、`docker ps` で worker が常駐しないことを確認する。検証で追加したアプリがあれば `~/claude-installed.md` に記載する

## 6. 仕上げ

- [x] 6.1 確認で見つかった仕様の誤りを `specs/*/spec.md` に反映し、`openspec validate baseline-existing-specs --strict` が再び通ることを確認する
- [x] 6.2 「確認の記録」を見直し、テストが無い要件の一覧と、次の改修で追加すべきテストの候補（要件名のみ）を `design.md` に残す。課題 1 `savedir` の `..` を、別の変更として提案するかをユーザに確認する

## Workflow follow-up

- 確認が済んだら、`openspec-verify-change` で検証し、`openspec-archive-change` でアーカイブして、主仕様（`openspec/specs/`）へ取り込む。
