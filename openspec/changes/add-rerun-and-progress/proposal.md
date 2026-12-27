# Proposal

## Why

WebUI で再実行できるのは失敗したダウンロードだけで、成功したものを取り直すには URL を送り直すしかない。また、実行中の行には「実行中」としか出ず、どこまで進んだのかが分からない。

## What Changes

- 「状況」と「最近」の行を**右へスワイプ**すると再実行する（左へのスワイプは、今までどおり記録を消す）。
- 完了したダウンロードも再実行できる。実行する前に、画面中央のダイアログで「ダウンロード先に同じファイルがある場合は上書きされます。」と確認する。
- 完了の再実行は、番号を付けず同じ名前で保存する。取得に成功してから置き換え、失敗したときは前のファイルを残す。
- 実行中の行に、取得の割合・速さ・残り時間を表示する。映像と音声の合成中も割合を表示する。
- **BREAKING**: 新しく URL を送って同じ名前のファイルがあるときの番号を、`名前 (1)` から `名前_001` の形に変える。すでに保存したファイルの名前は変わらない。

## Capabilities

### New Capabilities
- `job-rerun`: 終わったダウンロードをもう一度実行する操作と、そのときのファイルの扱い
- `download-progress`: 実行中のダウンロードの進み具合を、画面と API で知らせる
- `download-file-naming`: 保存先で名前が重なるときの、ファイル名の付け方

### Modified Capabilities

無し（`openspec/specs/` に既存の仕様は無い）。

## Impact

- 画面: `services/web/src/`（`app.js`・`style.css`・`en.js`）
- API: `services/api/src/`（`POST /download/retry` が、指定された完了の記録も受け付ける。`GET /jobs` に進み具合の項目が増える）
- ダウンロードの実行: `services/worker/src/`（Docker 版と Windows 版の両方で使う）
- 文書: `docs/manual/`（`webui.md`・`webui_en.md`・`api.md`・`download.md`）、`docs/architecture.md`
- 追加する依存は無い
