# ytdlp Server

日本語 | [English](README_en.md)

[ytdlp Server](https://nekono-dev.github.io/ytdlpServer/) は、自分のサーバで yt-dlp を動かし、動画を保存するソフトウェアです。

## 概要

スマートフォンの画面や API から URL を送ると、サーバが動画をダウンロードして保存します。
オプションと保存先は、サイトごとに決めておけます。ログインが必要なサイトにも対応しています。

認証の機能はありません。LAN の中で使い、外から使うときは [Cloudflare Access で利用者を制限してください](docs/manual/cloudflare.md)。

## 詳しい情報

- [導入](docs/manual/install.md)（Docker）
- [Windows 版](docs/manual/windows.md)（Docker 不要のアプリ）
- [画面で操作する](docs/manual/webui.md)
- [すべての文書](docs/README.md)
