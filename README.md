# ytdlp Server

ネットワーク内のサーバで yt-dlp を実行し、動画をダウンロードして保存する。ブラウザの画面と API のどちらからでも使える。

- サイトごとにオプションや保存先を決めておくと、画面から URL を送るだけで使われる。
- 複数の要求を順番に（設定により同時に）処理し、失敗したものは自動で再試行する。
- ログインが必要なサイトは、サーバ上のブラウザでログインした cookie を使って取得する。
- yt-dlp は自動で最新版に更新される。

> **注意**: 画面にも API にも認証は無い。LAN の中だけで使う（[公開範囲](docs/manual/operation.md#公開範囲)）。外部から使うときは、Cloudflare Access で利用者を必ず制限する（[手順](docs/manual/cloudflare.md)）。

## すぐに試す

Docker と docker-compose が必要（[導入](docs/manual/install.md)）。

1. `docker-compose.yml` の `dispatcher` の `volumes` で、保存先（`/mnt:/download` の左側）を自分の環境に合わせる。
2. 起動する。

   ```sh
   docker-compose up -d --build
   ```

3. ブラウザで `http://<IPアドレス>:8080/` を開き、動画の URL を送る（[画面で操作する](docs/manual/webui.md)）。API なら次のとおり。

   ```sh
   curl -H "Content-Type: application/json" -X POST "http://<IPアドレス>:5000/download" \
     -d '{"url": "https://www.youtube.com/watch?v=XXXXXXXXXX", "savedir": "unsorted"}'
   ```

HTTPS や Cloudflare Tunnel で使う構成もある（[使う構成を選ぶ](docs/manual/install.md#使う構成を選ぶ)）。

## 文書

| 読みたいこと                       | 文書                                                       |
| ---------------------------------- | ---------------------------------------------------------- |
| 導入・使い方・設定・困ったとき     | [使い方](docs/manual/README.md)                            |
| 全体の仕組み                       | [アーキテクチャ](docs/architecture.md)                     |
| 開発環境・テスト・変更の進め方     | [開発ガイド](docs/development.md)                          |

すべての文書は [docs/](docs/README.md) にある。

## ライセンス

[LICENSE](LICENSE) を参照。
