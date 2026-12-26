# Proposal

## Why

ファイル名の指定が無いとき、保存されるファイル名は題名だけになり、どの動画のファイルかを後から特定できない。`[ID]` が付くのは、送る側が `namefield`（ファイル名のひな形）に `%(title)s [%(id)s]` を書いたときだけで、WebUI からの送信では付かない。

## What Changes

- **BREAKING**: `namefield` が空のときのファイル名を、`題名` から `題名 [動画の ID]` に変える。WebUI・API・「後で実行」のすべてに効く。
- 題名が長いときは題名の方を短くし、`[ID]` は必ず残す。
- `namefield` を指定したときは、今までどおり指定のままの名前にする（`[ID]` を足さない）。
- WebUI のファイル名欄の薄い文字を、新しい規則に合わせる。

対象外: 保存済みのファイルの改名、`namefield` を指定したときの長い名前の切り方。

## Capabilities

### New Capabilities
- `output-filename`: 保存するファイル名の決まり

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- `services/api/src/function.py`: 既定のファイル名の組み立て
- `services/common/`・`services/worker/src/function.py`: 名前の長さの上限を api と worker で共有する
- `services/web/src/app.js`・`en.js`: 薄い文字
- `tests/`、`docs/architecture.md`、`docs/manual/download.md`・`webui.md`・`webui_en.md`
- 「状況」の一覧は実際のファイル名を出しているため、題名の後ろに `[ID]` が付いて見える
- 題名だけの名前で保存済みの動画を送り直すと、別の名前のファイルとしてもう 1 つ保存される（今は ` (1)` が付いて保存される）
