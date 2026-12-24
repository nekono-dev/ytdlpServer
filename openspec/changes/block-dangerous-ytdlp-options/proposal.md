# Proposal

## Why

`options` に渡せる yt-dlp のオプションの検査は、ログイン情報に関わるものしか拒否していない。API に届く人は誰でも、コンテナの中で任意のコマンドを実行でき、保存先の外へファイルを書ける。コンテナは root で動き、cookie の保存先と動画の保存先を読み書きできるため、cookie の持ち出しや動画の破壊につながる。

現行のイメージ（yt-dlp 2026.12.12）の中で yt-dlp を直接動かし、次を確かめた。

| できてしまうこと         | 確かめた指定                                                                                                             |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------ |
| コマンドの実行           | `--exec`、`--exec-before-download`、`--use-postprocessor Exec:…`、`--config-locations`、`--plugin-dirs`、`--ffmpeg-location` |
| 保存先の外への書き込み   | `-o infojson:<パス>`、`--print-to-file`、`--download-archive`、`--downloader-args`                                       |
| 今の検査のすり抜け       | 省略形（`--netrc-cm` は `--netrc-cmd` として働く）、短い形をまとめた指定（`-4u`）                                        |

## What Changes

- **BREAKING**: コマンドの実行、プログラムや設定の読み込み、書き込み先の指定、サーバ内のファイルの読み取りにつながるオプションを拒否する（API は 400 を返す）。対象の一覧は design.md。
- 長いオプションの省略形と、短いオプションをまとめた指定も、同じ基準で拒否する。
- オプションの終わりを示す `--` を拒否する。サーバが後ろに付ける保存先の指定が効かなくなるため。
- 拒否の応答は、オプション名だけを示し、値は示さない。cookie プロファイルの案内は、ログイン情報のオプションのときだけ出す。
- worker も実行の直前に同じ検査をする。更新前に積まれたジョブや予約も防ぐため。

形式の選択（`-f`）、変換（`-x`、`--merge-output-format`）、字幕、`--extractor-args`、`--force-overwrites` など、[使い方](../../../docs/manual/download.md)に載せている指定は、今までどおり使える。

## Capabilities

### New Capabilities

- `ytdlp-option-policy`: 利用者が `options` で指定できる yt-dlp のオプションの範囲と、範囲外を指定したときの扱い

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- コード: `services/common/cookies.py` の検査、`services/api/src/main.py`、`services/worker/src/main.py`・`function.py`、テスト
- API: `/download` と `/schedule` で、拒否するオプションが増える。応答の形は変わらない
- 文書: `docs/manual/download.md`・`login.md`・`api.md`、`docs/architecture.md` の安全面の記述
- 依存の追加は無い
