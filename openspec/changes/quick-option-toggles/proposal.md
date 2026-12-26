# Proposal

## Why

再生リストの中の動画を開いたときの URL（`watch?v=…&list=…`）を送ると、リスト全体が保存される。1 本だけ保存する指定（`--no-playlist`）はよく使うが、画面では文字で書くしかなく、書いても受け付けの解析で取り除かれるため効かない。

また、「mp4 にまとめる」と「音声だけ保存する」は同時に入れられるが、結果は常に音声だけになり、mp4 の指定は意味を持たない。

## What Changes

- 画面の「オプション」に、`--no-playlist` の切り替え「プレイリスト全体ではなく 1 本だけ保存する」を加える。
- **BREAKING**: `--no-playlist` を、受け付けの解析でも有効にする。これまで API に `--no-playlist` を付けてもリスト全体が保存されていたが、動画を指す URL では 1 本だけになる。付けていない要求の結果は変わらない。
- 「mp4 にまとめる」と「音声だけ保存する」は、片方を入れるともう片方が外れるようにする。

## Capabilities

### New Capabilities
- `quick-options`: 画面で、よく使うオプションを文字を書かずに切り替える操作と、同時に使わない組の扱い
- `playlist-selection`: 再生リストを含む URL から、どの動画を保存するかの指定

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- `services/web/src/app.js`・`en.js`: 切り替えの追加と、片方を外す処理
- `services/api/src/function.py`: `--no-playlist` を取り除く処理をやめる
- `services/common/ytdlp_options.py`: 使われなくなる `without_flag` を消す
- `tests/`、`docs/manual/webui.md`・`download.md`
- 保存済みの設定と、worker の動作は変わらない
