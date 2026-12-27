# Proposal

## Why

Bilibili の画面の言語を選んだときの URL（`bilibili.com/zh-Hans/video/BV…` など）を送ると、`The extracted extension ('html') is unusual` と出て保存できない。原因は 2 つ重なっている。

1. yt-dlp が言語付きの URL を Bilibili の動画と認識できず、埋め込み用のページ（html）を動画とみなす。
2. 言語の部分を取り除いても、yt-dlp が既定で名乗るブラウザ名（User-Agent。接続元のソフトの名前）を Bilibili が拒み、`HTTP Error 412` になる。

どちらも、2026-12-26 時点の最新版の yt-dlp（2026.12.12）で直っていない。サイト固有の事情なので、コードに判定を埋め込まず、利用者が見て直せる形にしたい。

## What Changes

- サイトごとの処理を JSON で書く仕組み（モジュール）を加える。最初にできることは、URL のパスの書き換えと、yt-dlp のオプションの追加の 2 つ。ほかの処理は、必要になったときに足す。
- Bilibili 用のモジュールを標準で同梱する。言語の部分を取り除き、`User-Agent:yt-dlp` を付ける。何も指定しなければ、画面からでも API からでも効く。
- 画面のサイトの設定に、モジュールの欄を加える。Bilibili では、標準のモジュール（User-Agent の指定を含む）を最初から設定済みとして表示する。
- API の `/download` と `/schedule` の本文に、JSON を base64 にした `module` を加える（省略できる）。
- 直す前に失敗した記録も、再試行すれば保存できるようにする。

## Capabilities

### New Capabilities
- `site-modules`: サイトごとの処理を JSON で書き、画面の設定や API で指定する仕組み
- `bilibili-video-urls`: Bilibili の動画の URL を、書き方の違いによらず保存できるようにする決まり

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- `services/common/`: モジュールの検査と適用、標準のモジュールの JSON
- `services/api/src/`: 本文の `module`、サイトの設定、予約・解析中の記録・ジョブへの引き継ぎ
- `services/worker/src/`: ジョブの記録への引き継ぎ、実行直前の検査と適用
- `services/web/src/`: サイトの設定と「今回だけ変える」の欄、英語の表示
- `tests/`、`docs/architecture.md`、`docs/manual/`（`api.md`・`download.md`・`webui.md`・`webui_en.md`・`troubleshooting.md`）
- 既存の API の項目と、保存済みの設定・記録はそのまま使える
- Windows 版は同じ処理を使う。`services/windows/ytdlp_server.spec` で、標準のモジュールの JSON を実行ファイルに含める
