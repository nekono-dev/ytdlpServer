# Proposal

## Why

Bilibili の画面の言語を選んだときの URL（`bilibili.com/zh-Hans/video/BV…` など）を送ると、`The extracted extension ('html') is unusual` と出て保存できない。原因は 2 つ重なっている。

1. yt-dlp が言語付きの URL を Bilibili の動画と認識できず、埋め込み用のページ（html）を動画とみなす。
2. 言語の部分を取り除いても、yt-dlp が既定で名乗るブラウザ名（User-Agent。接続元のソフトの名前）を Bilibili が拒み、`HTTP Error 412` になる。

どちらも、2026-12-26 時点の最新版の yt-dlp（2026.12.12）で直っていない。

## What Changes

- Bilibili の動画の URL に言語の部分があれば取り除いてから、yt-dlp に渡す。
- Bilibili の動画の URL と短縮 URL（`b23.tv`）では、yt-dlp に `--add-headers User-Agent:yt-dlp` を自動で付ける。利用者が User-Agent を書いたときは、そちらを使う。
- 直す前に失敗した記録も、再試行すれば保存できるようにする。

## Capabilities

### New Capabilities
- `bilibili-video-urls`: Bilibili の動画の URL を、書き方の違いによらず保存できるようにする決まり

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- `services/common/ytdlp_options.py`: URL の書き換えと、自動で付くオプション
- `services/api/src/function.py`、`services/worker/src/function.py`: 上の処理を呼ぶ
- `services/web/src/app.js`: 自動で付くオプションの表示
- `tests/`、`docs/manual/download.md`、`docs/manual/troubleshooting.md`
- API の形と、保存済みの設定は変わらない
- Windows 版（PR #11）は同じ共通処理を使うが、呼び出す側のファイル名が変わっている。取り込むときに、呼び出しの追加を合わせる
