# Proposal

> 実装を始めるときは、先に [HANDOFF.md](HANDOFF.md) を読む。

## Why

WebUI で再実行できるのは失敗したダウンロードだけで、成功したものを取り直すには URL を送り直すしかない。また、実行中の行には「実行中」としか出ず、どこまで進んだのかが分からない。終わったことも、画面を開かないと分からない。

## What Changes

- 「状況」と「最近」の行を**右へスワイプ**すると再実行する（左へのスワイプは、今までどおり記録を消す）。
- 完了したダウンロードも再実行できる。実行する前に、画面中央のダイアログで「ダウンロード先に同じファイルがある場合は上書きされます。」と確認する。
- 完了の再実行は、番号を付けず同じ名前で保存する。取得に成功してから置き換え、失敗したときは前のファイルを残す。
- 実行中の行に、取得の割合・速さ・残り時間を表示する。映像と音声の合成中も割合を表示する。
- iPhone のホーム画面に追加したアプリで、動画ごとの完了と失敗の通知を受け取れるようにする。
- 通知を使える開き方では、下のタブの「サイト」の右に「通知」を出す。この端末の通知の切り替え、完了と失敗の切り替え、通知の履歴（「状況」の記録とは別に保存する）を置く。
- Windows 版に SSL（HTTPS）を加える。規定は今までどおり HTTP で、初回起動のダイアログか設定画面で有効にする。
- 通知を受け取るための手順のページ `setup.html` を、操作画面とは別に用意する。
- ここまでの変更は、特に断らない限り Docker 版と Windows 版の両方に入れる。
- **BREAKING**: 新しく URL を送って同じ名前のファイルがあるときの番号を、`名前 (1)` から `名前_001` の形に変える。すでに保存したファイルの名前は変わらない。

画面の見た目は、[ui/README.md](ui/README.md) の画像と値を基準にする。

## Capabilities

### New Capabilities
- `job-rerun`: 終わったダウンロードをもう一度実行する操作と、そのときのファイルの扱い
- `download-progress`: 実行中のダウンロードの進み具合を、画面と API で知らせる
- `download-file-naming`: 保存先で名前が重なるときの、ファイル名の付け方
- `push-notification`: ダウンロードの完了と失敗を、登録した端末へ知らせる通知
- `windows-ssl`: Windows 版で、通知に必要な SSL を選んで有効にする操作と、証明書の扱い
- `notification-setup-guide`: 通知を受け取るまでの手順を示すページ

### Modified Capabilities

無し（`openspec/specs/` に既存の仕様は無い）。

## Impact

- 画面: `services/web/src/`（`app.js`・`style.css`・`en.js`）
- API: `services/api/src/`（`POST /download/retry` が、指定された完了の記録も受け付ける。`GET /jobs` に進み具合の項目が増える）
- ダウンロードの実行: `services/worker/src/`（Docker 版と Windows 版の両方で使う）
- 文書: `docs/manual/`（`webui.md`・`webui_en.md`・`api.md`・`download.md`）、`docs/architecture.md`
- 通知: `services/web/src/`（通知を受けるためのスクリプトと `setup.html`）、`services/api/src/`（登録と送信）、`services/web/nginx/default.conf` と `services/windows/src/gateway.py`（行き先の追加）
- Windows 版: `services/windows/src/`（`gateway.py`・`server.py`・`app_config.py`・`settings_window.py`・`ytdlp_server.py`）、組み込む部品とライセンス文の一覧、`docs/manual/windows.md`
- 追加する依存: `cryptography`（通知の暗号化と証明書の作成）。Docker 版は api のイメージ、Windows 版はアプリに入れる
- 通知を送るため、サーバからインターネット上の通知の配信先への通信が要る
