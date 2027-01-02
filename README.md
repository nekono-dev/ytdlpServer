# ytdlp Server

日本語 | [English](README_en.md)

> [!IMPORTANT]
> このリポジトリは [nlabo-org/ytdlpServer](https://github.com/nlabo-org/ytdlpServer) へ移りました。ここは更新されません。
> Docker 版を使っている場合は、[取得元を切り替えてください](docs/manual/operation.md#取得元を-nlabo-org-に切り替える最初の-1-回だけ)。Windows 版は、v2.1.0 に更新すると、以後の新しい版を移転先で確認します。

[ytdlp Server](https://ytdlpserver.nlabo.org/) は、自分のサーバで yt-dlp を動かし、動画を保存するソフトウェアです。

## 概要

スマートフォンの画面や API から URL を送ると、サーバが動画をダウンロードして保存します。
オプションと保存先は、サイトごとに決めておけます。ログインが必要なサイトにも対応しています。

認証の機能はありません。LAN の中で使い、外から使うときは [Cloudflare Access で利用者を制限してください](docs/manual/cloudflare.md)。

## 詳しい情報

- [導入](docs/manual/install.md)（Docker）
- [Windows 版](docs/manual/windows.md)（Docker 不要のアプリ）
- [画面で操作する](docs/manual/webui.md)
- [すべての文書](docs/README.md)
