# Proposal

## Why

再生リストの中の動画を開いたときの URL（`watch?v=…&list=…`）を送ると、リスト全体が保存される。リスト全体を保存するのは、リストそのものの URL を送ったときだけにしたい。今は `--no-playlist` を書いても、受け付けの解析で取り除かれるため効かない。

また、「mp4 にまとめる」と「音声だけ保存する」は同時に入れられるが、結果は常に音声だけになり、mp4 の指定は意味を持たない。

自動で付くオプションは、画面からは分からない。

## What Changes

- **BREAKING**: `--no-playlist` を、受け付けの解析に自動で付ける。動画とリストの両方を指す URL では 1 本だけを保存する。リストだけを指す URL では、今までどおり全部を保存する。API を直接呼んだときも同じ。
- `--yes-playlist` を書いたときは、そちらを優先し、リスト全体を保存する。
- 「オプションを直接書く」欄が空のとき、自動で付くオプションを薄い文字で示す。
- 「mp4 にまとめる」と「音声だけ保存する」は、片方を入れるともう片方が外れるようにする。

## Capabilities

### New Capabilities
- `quick-options`: 画面でのオプションの切り替え、同時に使わない組の扱い、自動で付くオプションの表示
- `playlist-selection`: 再生リストを含む URL から、どの動画を保存するかの決まり

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- `services/web/src/app.js`・`en.js`: 片方を外す処理と、薄い文字の表示
- `services/api/src/function.py`: 解析に `--no-playlist` を付ける
- `services/common/ytdlp_options.py`: 使われなくなる `without_flag` を消す
- `tests/`、`docs/architecture.md`、`docs/manual/webui.md`・`webui_en.md`・`download.md`
- 保存済みの設定と、worker の動作は変わらない
