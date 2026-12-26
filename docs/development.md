# 開発ガイド

仕組みは[アーキテクチャ](architecture.md)を参照。

## ディレクトリ構成

```text
.
├── docker-compose.yml             基本構成（HTTP）
├── docker-compose.nginx.yml       HTTPS の構成
├── docker-compose.cloudflare.yml  Cloudflare Tunnel の構成
├── .env.template                  環境ごとの設定の見本（写して .env を作る）
├── services/
│   ├── api/                       API サーバ
│   ├── worker/                    dispatcher・worker・yt-dlp の更新
│   ├── browser/                   ログイン用ブラウザ
│   ├── web/                       操作画面と入口（nginx）
│   └── common/                    api・worker・browser で共有するコード
├── landing/                       ランディングページ（[説明](landing.md)）
├── tests/                         単体テスト。e2e/ は操作画面のテスト
├── docs/                          文書
├── openspec/                      変更の計画（作業用。恒久的な説明は docs/ に置く）
├── cookies/                       cookie の保存先（起動後にできる。コミットしない）
└── settings/                      サイトの設定（同上）
```

`services/api`・`worker`・`browser` は、どれも `Dockerfile`・`requirements.txt`・`src/` を持つ。主なファイルは次のとおり。

| ファイル                        | 内容                                             |
| ------------------------------- | ------------------------------------------------ |
| `api/src/main.py`               | HTTP の入口                                      |
| `api/src/function.py`           | URL の解析とジョブの組み立て                     |
| `api/src/intakes.py`            | 解析を待たない受け付けの記録                     |
| `api/src/job_status.py`         | 状況の一覧の組み立て                             |
| `api/src/site_settings.py`      | サイトの設定の読み書き                           |
| `worker/src/dispatcher.py`      | worker の起動の判断                              |
| `worker/src/backends.py`        | worker コンテナの起動・停止                      |
| `worker/src/main.py`            | worker 本体                                      |
| `worker/src/jobs.py`            | ジョブの取り出し・状態の変更・異常終了の後始末   |
| `worker/src/function.py`        | yt-dlp の実行と保存先の決定                      |
| `worker/src/updater.py`         | yt-dlp の更新。api のイメージを作るときにも使う  |
| `browser/src/main.py`           | ログイン操作の HTTP と WebSocket の入口          |
| `browser/src/session.py`        | ログイン操作の開始・保存・時間切れ               |
| `browser/src/browser.py`        | Chromium の起動、画面の配信、入力                |
| `browser/src/netscape.py`       | cookie の絞り込みと形式の変換                    |
| `web/nginx/default.conf`        | 入口の行き先と、別のサイトからの操作の拒否       |
| `web/src/app.js`                | 操作画面。タブ、サイトの編集、下から開く欄       |
| `web/src/login.js`              | 操作画面のうち、ログイン中の画面                 |
| `web/src/gesture.js`            | スワイプと、ブラウザの戻る操作                   |
| `web/src/api.js`                | サーバの呼び出し                                 |
| `web/src/i18n.js`・`en.js`      | 画面の言語の切り替えと、英語の対訳               |
| `web/src/manifest.json`・`icons/` | アプリとしてインストールするための情報とアイコン |

- 画面の文は、コードに日本語で `t("…")` と書き、英語を `en.js` に加える。加え忘れはテストで見つかる。
- アイコンは `web/src/icons/icon.svg` を直し、`npm run web:icons` で PNG を作り直して一緒にコミットする。絵柄は、端末が色を付け替えられるよう 1 色にし、円に切り抜かれても欠けないよう中央の直径 80% に収める。
- イメージの中では、`common/` と各 `src/` の中身が同じ場所（`/workspace`）に置かれる。`common/` のファイルを各 `src/` に複製しない（テストで検査している）。
- イメージを作るときの基準の場所（ビルドコンテキスト）は、web 以外はリポジトリの直下。単体で作る場合は `docker build -f services/api/Dockerfile .` のようにする。

## 動かす

```sh
docker compose up -d --build
docker compose logs -f web api dispatcher browser
```

コードを変えたら、もう一度 `up -d --build` を実行する。

## テスト

Python 3.12 と Node.js 22 を使う。Redis・yt-dlp・Chromium は偽物に差し替えるため、用意しなくてよい（操作画面のテストだけは、Playwright 用のブラウザを使う）。

```sh
python3 -m venv .venv
.venv/bin/pip install -r services/api/requirements.txt -r services/worker/requirements.txt -r services/browser/requirements.txt
.venv/bin/python -m unittest discover -s tests

npm ci
npx playwright install --with-deps chromium
npm run test:e2e
```

| ファイル                                         | 対象                                              |
| ------------------------------------------------ | ------------------------------------------------- |
| `test_api.py`                                    | API の入口                                        |
| `test_api_web.py`                                | 画面のための API（設定・受け付け・状況）          |
| `test_cookies.py`                                | `common/` の cookie 処理、複製が無いことの検査    |
| `test_options.py`                                | 使えるオプションの検査、使い方の一覧との一致      |
| `test_worker.py`・`test_worker_runtime.py`       | ジョブの実行・記録・停止・保存先                  |
| `test_dispatcher.py`・`test_dispatch_loop.py`    | worker の起動の判断、コンテナの操作               |
| `test_updater.py`・`test_updater_asset.py`       | yt-dlp の更新                                     |
| `test_browser.py`                                | ログイン操作、入力の変換、制御用の API            |
| `test_i18n.py`                                   | 画面の文に英語の対訳がそろっていること            |
| `test_docs.py`                                   | 文書のリンク切れ                                  |
| `e2e/web-app.spec.ts`・`e2e/web-login.spec.ts`   | 操作画面（`services/web`）。api の応答は `e2e/fake_web.py` が返す |
| `e2e/landing.spec.ts`                            | ランディングページの言語の切り替えと、画面の幅    |

操作画面だけを見るときは、`.venv/bin/python tests/e2e/fake_web.py` を実行して `http://127.0.0.1:18081/` を開く。
コンテナの組み立てと起動は、`tests/compose-smoke.sh` で確かめる。`docker-compose.nginx.yml` で実際に起動し（ポートは空いているものを使う）、終わっても止めないので、使っているサーバでは実行しない。

### 自動で動く検査

プルリクエストを作るか更新したときと、`main` に入ったときに、GitHub Actions（`.github/workflows/ci.yml`）が次の 3 つを同時に動かす。

| 名前      | 内容                                                     |
| --------- | -------------------------------------------------------- |
| `unit`    | 単体テスト（文書のリンク切れの検査を含む）               |
| `e2e`     | 操作画面とランディングページのテスト                     |
| `compose` | コンテナの組み立てと起動、入口から各サービスへの到達     |

## 変更の進め方

- 動作・API・設定・データの形を変えるときは、OpenSpec で計画を書いてから実装する（[CLAUDE.md](../CLAUDE.md)）。計画は作業用で、終わった後に手入れはしない。
- 後に残す説明は、同じ変更の中で `docs/` に書く（[書く場所の決まり](README.md#書く場所の決まり)）。
- ブランチの扱いは[ブランチ運用](branch-rule_ja.md)を参照。
