# 開発ガイド

仕組みは[アーキテクチャ](architecture.md)を参照。

## ディレクトリ構成

```text
.
├── docker-compose.yml             基本構成（HTTP）
├── docker-compose.nginx.yml       HTTPS の構成
├── docker-compose.cloudflare.yml  Cloudflare Tunnel の構成
├── .env.template                  環境ごとの設定の見本（写して .env を作る）
├── .env.landing.template          ランディングページを手元から配置するときの鍵の見本（[説明](landing.md#手元から配置する)）
├── services/
│   ├── api/                       API サーバ
│   ├── worker/                    dispatcher・worker・yt-dlp の更新
│   ├── browser/                   ログイン用ブラウザ
│   ├── web/                       操作画面と入口（nginx）
│   ├── updater/                   自動更新
│   ├── windows/                   Windows 版のアプリと、ログインの確認用の exe
│   └── common/                    api・worker・browser で共有するコード
├── landing/                       ランディングページとお試しページ（[説明](landing.md)）
├── tests/                         単体テスト。e2e/ は操作画面のテスト
├── docs/                          文書
├── openspec/                      変更の計画（作業用。恒久的な説明は docs/ に置く）
├── cookies/                       cookie の保存先（起動後にできる。コミットしない）
└── settings/                      サイトの設定（同上）
```

`services/api`・`worker`・`browser` は、どれも `Dockerfile`・`requirements.txt`・`src/` を持つ。`src/main.py` は、どれも Docker 版の起動だけを受け持つ（Redis への接続、待ち受けの開始、終了の合図の受け取り。dispatcher では `dispatcher.py`）。本体は別のファイルに分け、Windows 版と共用する。主なファイルは次のとおり。

| ファイル                        | 内容                                             |
| ------------------------------- | ------------------------------------------------ |
| `api/src/api_app.py`            | API の本体（HTTP の入口）                        |
| `api/src/probe.py`              | URL の解析とジョブの組み立て                     |
| `api/src/intakes.py`            | 解析を待たない受け付けの記録                     |
| `api/src/job_status.py`         | 状況の一覧の組み立て                             |
| `api/src/site_settings.py`      | サイトの設定の読み書き                           |
| `worker/src/dispatch.py`        | worker の起動の判断（dispatcher の本体）         |
| `worker/src/dispatcher.py`      | dispatcher の起動。yt-dlp の更新も呼ぶ           |
| `worker/src/backends.py`        | worker コンテナの起動・停止                      |
| `worker/src/worker_run.py`      | ジョブ 1 件の取得・実行・記録（worker の本体）   |
| `worker/src/jobs.py`            | ジョブの取り出し・状態の変更・異常終了の後始末   |
| `worker/src/download.py`        | yt-dlp の実行と保存先の決定                      |
| `worker/src/updater.py`         | yt-dlp の更新。api のイメージを作るときにも使う  |
| `browser/src/login_app.py`      | ログイン操作の HTTP と WebSocket の入口          |
| `browser/src/session.py`        | ログイン操作の開始・保存・時間切れ               |
| `browser/src/browser.py`        | Chromium の起動、画面の配信、入力                |
| `browser/src/netscape.py`       | cookie の絞り込みと形式の変換                    |
| `windows/src/windows_browser.py` | PC の Chrome・Edge の起動と停止。残りは `browser.py` を使う |
| `windows/src/touch_to_mouse.py` | スマートフォンの指の操作を、マウスの操作へ直す   |
| `windows/src/winjob.py`         | 子プロセスをまとめて止める仕組み（ジョブオブジェクト） |
| `windows/src/thread_backend.py` | worker をコンテナの代わりにスレッドで動かす      |
| `windows/src/gateway.py`       | Windows 版の入口。画面・API・ログインを 1 つのポートで受け、LAN の外と別のサイトからの操作を断る |
| `windows/src/ytdlp_server.py`  | Windows 版の起動、通知領域からの操作、終了と再起動 |
| `windows/src/server.py`        | 入口・API・ダウンロードの実行をまとめて始める    |
| `windows/src/app_config.py`    | `config.toml` の読み書きと検査、ひな形           |
| `windows/src/settings_window.py` | 設定画面。`--settings` で、別のプロセスとして動く |
| `windows/src/ssl_windows.py` | 初回の SSL の確認と、証明書を入れる画面。`--welcome`・`--certificate` で、別のプロセスとして動く |
| `windows/src/certs.py`・`netinfo.py` | SSL の証明書の作成と更新、PC の LAN の設定の読み取り |
| `windows/src/update_check.py`   | 新しい版の確認と通知、自動更新                   |
| `windows/src/winget.py`・`exe_lock.py` | winget での導入・置き換え・更新・アンインストール、yt-dlp の起動と重ねない印 |
| `windows/src/tray.py`・`autostart.py` | 通知領域のアイコン、サインイン時の起動    |
| `windows/src/single_instance.py`・`log_file.py` | 二重起動の防止、ログファイル    |
| `windows/src/login_check.py`    | ログインの確認用の exe の本体                    |
| `windows/tools/build.py`        | exe と zip の作成、中身の検査                    |
| `windows/tools/licensing.py`    | 組み込んだソフトウェアのライセンス文の収集と検査 |
| `windows/tools/check_tag.py`    | Release を作ってよいタグかの判定                 |
| `updater/src/self_update_watch.py` | 自動更新の確認役（常駐）。実行役を起動する   |
| `updater/src/self_update_apply.py` | 自動更新の実行役。取り込み、入れ替え、復旧   |
| `updater/src/self_update_repo.py`・`self_update_docker.py`・`self_update_stack.py` | Git の操作、docker の呼び出し、作業中と起動の確認 |
| `updater/src/self_update_github.py`・`self_update_state.py` | 最新のコミットと CI の確認、進み具合の記録 |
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
| `test_ytdlp_process.py`                          | yt-dlp のコマンド（Docker 版と Windows 版）と起動  |
| `test_windows_ytdlp.py`                          | 偽の `yt-dlp.exe`（`fake_ytdlp.py`）の起動と停止。本物のプロセスを使い、Windows だけで動く |
| `test_file_names.py`                             | Windows で使える名前への変換、ファイルの置き換え  |
| `test_worker.py`・`test_worker_runtime.py`       | ジョブの実行・記録・停止・保存先                  |
| `test_store.py`                                  | 記録の保存先。同じテストを `LocalStore` と本物の Redis に実行する |
| `test_restart.py`                                | 記録のファイルを開き直した後も、続きから動くこと  |
| `test_dispatcher.py`・`test_dispatch_loop.py`    | worker の起動の判断、コンテナの操作               |
| `test_thread_backend.py`                         | スレッドの worker の同時実行・停止・再起動後の再試行 |
| `test_gateway.py`                                | Windows 版の入口。断る条件、振り分け、応答のヘッダが nginx と同じこと |
| `test_app_config.py`                             | Windows 版の設定ファイルとログ                    |
| `test_update_check.py`                           | Windows 版の、新しい版の確認と自動更新。配布元には問い合わせない |
| `test_winget.py`                                 | winget での導入・置き換え・更新・アンインストール。環境変数 `WINGET_TEST` を付けたときだけ、本物の winget で yt-dlp などを入れて試す（使い捨ての Windows で動かす） |
| `test_windows_app.py`                            | Windows 版の起動・終了・再起動・二重起動・自動起動。Windows だけで動く |
| `test_check_tag.py`                              | Release を作ってよいタグの判定                    |
| `test_updater.py`・`test_updater_asset.py`       | yt-dlp の更新                                     |
| `test_self_update.py`                            | 自動更新。本物の Git と、偽の docker を使う       |
| `test_browser.py`                                | ログイン操作、入力の変換、制御用の API            |
| `test_licensing.py`                              | Windows 版に付けるライセンス文の収集と検査        |
| `test_touch_to_mouse.py`                         | 指の操作からマウスの操作への変換（Windows 版）    |
| `test_windows_login.py`                          | Windows 版のログイン。本物の Edge・Chrome を使い、Windows だけで動く |
| `test_i18n.py`                                   | 画面の文に英語の対訳がそろっていること            |
| `test_docs.py`                                   | 文書のリンク切れ                                  |
| `e2e/web-app.spec.ts`・`e2e/web-login.spec.ts`   | 操作画面（`services/web`）。api の応答は `e2e/fake_web.py` が返す。主なものは、Windows 版の入口と本物の API（`e2e/fake_windows.py`）に対しても実行する |
| `e2e/landing.spec.ts`                            | ランディングページの言語の切り替えと、画面の幅    |
| `e2e/landing-demo.spec.ts`                       | お試しページの操作。ダミーの値でのログインから完了まで |
| `test_landing.py`                                | 公開するランディングページの組み立て              |

ほかのテストは、Redis の代わりにメモリ上の `LocalStore` を使う。本物の Redis と動作が同じことは `test_store.py` で確かめる。Redis の分は、空の Redis を `REDIS_TEST_URL` で示したときだけ動く（CI では必ず動く）。`local_store.py` に操作を足すときは、このテストにも足す。

```sh
docker run -d --rm --name redis-test -p 127.0.0.1:16379:6379 redis:8
REDIS_TEST_URL=redis://127.0.0.1:16379 python3 -m unittest tests/test_store.py
docker stop redis-test
```

操作画面だけを見るときは、`.venv/bin/python tests/e2e/fake_web.py` を実行して `http://127.0.0.1:18081/` を開く。
コンテナの組み立てと起動は、`tests/compose-smoke.sh` で確かめる。`docker-compose.nginx.yml` で実際に起動し（ポートは空いているものを使う）、終わっても止めないので、使っているサーバでは実行しない。

自動更新を変えたら、`tests/self-update-smoke.sh` も実行する。手元に配布元の Git・偽の CI の応答・イメージの配布元を立て、成功・失敗・途中での停止・外部のイメージの更新を、本物のコンテナで確かめる。15 分ほどかかり、終わると片付ける。sudo が要るので、検証用のサーバで実行する。

### 自動で動く検査

プルリクエストを作るか更新したときと、`main` に入ったときに、GitHub Actions（`.github/workflows/ci.yml`）が次の 5 つ（下の表の `release` と `landing` 以外）を同時に動かす。GitHub の Actions の画面から、手で動かすこともできる。

| 名前      | 内容                                                     |
| --------- | -------------------------------------------------------- |
| `unit`    | 単体テスト（文書のリンク切れの検査を含む）               |
| `e2e`     | 操作画面とランディングページのテスト                     |
| `compose` | コンテナの組み立てと起動、入口から各サービスへの到達     |
| `windows-unit` | Windows での単体テスト。`yt-dlp.exe` の起動と停止も確かめる |
| `windows` | exe の作成、ライセンス文の検査、本物のブラウザでの確認。アプリは、実行の画面の Artifacts に `ytdlp-server-<実行の番号>` の名前で 14 日残る（タグのときは Release に付くので残さない） |
| `release` | `v` で始まるタグを付けたときだけ動く。下の「Release」を参照 |
| `landing` | `release` が成功した後に動く。[ランディングページ](landing.md#公開する)を Cloudflare の本番へ配置する |

プルリクエストでは、`.github/workflows/landing-preview.yml` も動く。ランディングページのプレビューを Cloudflare へ配置して URL をコメントに書き、閉じたら消す。fork からのプルリクエストは対象外。

ランディングページだけを本番へ公開するときは、`.github/workflows/landing-deploy.yml` を[手動で動かす](landing.md#ページだけを手動で公開する)。

## Windows 用の exe

exe と zip は GitHub Actions の `windows` で作る。手元で作ったものは配布しない。Windows の手元で試すときは、Python 3.12.10 で次を実行すると、`build/windows/dist/` にフォルダ、`build/windows/` に zip ができる。

```powershell
pip install -r services/windows/requirements.txt -r services/windows/requirements-build.txt
python services/windows/tools/build.py ytdlp_server
```

動いているアプリは、`ytdlp-server.exe --quit` で終わらせ、`--restart` で起動し直せる。環境変数 `YTDLP_DATA_DIR` でデータの置き場を、`YTDLP_APP_DIR` で設定ファイルと既定の保存先の置き場を変えると、普段のものと別に動く。

アプリ自身の版は、タグから作るときだけ exe に入る（`version.txt`）。ほかの exe では、アプリ自身の新しい版を確認しない。

### Release

`v` で始まるタグを main のコミットに付けて push すると、ほかの検査がすべて成功した後に、同じ実行で検査した zip を付けた Release が自動で公開される。取り消しの間は無いので、タグを付ける前に、手動の実行で作った exe で動作を確かめる。

- タグが main の本線（取り込まれた側の枝のコミットは含まない）に無ければ、失敗にして公開しない（`check_tag.py`）。
- 途中で失敗すると、公開前の下書きが残る。実行をやり直すと、その下書きを使って公開する。
- タグは Docker 版と共通なので、Docker 版だけの変更でも、その版の Windows 版が公開される。

### ライセンス文

zip には、組み込んだソフトウェアごとの著作権表示とライセンスの本文（`licenses/`）と、目次（`THIRD-PARTY-NOTICES.md`）が入る。対象は、PyInstaller が実際に組み込んだファイルから決まる。次のときは作成が失敗するので、合わせて直す。

| 失敗の内容 | 直し方 |
| --- | --- |
| 「組み込まないと決めたもの」が入った | exe の作成の指定（`*.spec` の `excludes`）で除く。理由は `bundled.json` の `refused` にある |
| ライセンス文が無い | 配布元の本文を `services/windows/licenses/` に置き、`bundled.json` の `python_packages` の `extra_texts` に書く |
| どのソフトウェアのものか分からない | 持ち主を調べ、`bundled.json` の `components` に、名前・版・入手先・本文・ファイル名を加える |
| 版が違う | Python の版を変えたときに起きる。その版の `PCbuild/get_externals.bat` を見て、`bundled.json` の版と本文を合わせる |

使う部品は `services/windows/requirements.txt` に版を固定して書く。Docker 版の一覧とは分け、yt-dlp とその追加部品は入れない。

## 変更の進め方

- 動作・API・設定・データの形を変えるときは、OpenSpec で計画を書いてから実装する（[CLAUDE.md](../CLAUDE.md)）。計画は作業用で、終わった後に手入れはしない。
- main に入った変更は、自動更新を有効にしたサーバで、確認なしに動く。起動しない版は元に戻されるので、保存するデータの形を変えるときは、1 つ前の版でも読める形にする。
- Redis の大きな版を上げるときは、3 つの compose ファイルの `image: redis:8` と `ci.yml` を一緒に変える。古い版に戻せるよう、更新の前に写しを取ることを、リリースの説明に書く。
- 後に残す説明は、同じ変更の中で `docs/` に書く（[書く場所の決まり](README.md#書く場所の決まり)）。
- ブランチの扱いは[ブランチ運用](branch-rule_ja.md)を参照。
