# 運用と設定

[使い方の目次](README.md)

## 日常の操作

```sh
# ログを見る
docker-compose -f <ファイル> logs -f

# 更新する
git pull
docker-compose -f <ファイル> up -d --build

# worker の最大数を変える
WORKER_MAX=8 docker-compose -f <ファイル> up -d

# 再起動する
docker-compose -f <ファイル> restart

# 停止する
docker-compose -f <ファイル> down
```

## ジョブの状態を見る

`http://<IPアドレス>:5540`（Redis Insight）で、Redis の中身を見られる。

| キー                              | 内容                         |
| --------------------------------- | ---------------------------- |
| `ytdlp:queue`                     | 実行待ち                     |
| `ytdlp:jobs:in_progress:<ジョブ id>` | 実行中                       |
| `ytdlp:jobs:completed:<ジョブ id>`   | 完了                         |
| `ytdlp:jobs:failed:<ジョブ id>`      | 失敗（`error` に理由が入る） |

記録は 7 日で消える。

## 設定

`<ファイル>` と同じ場所の `.env` に書いて、`docker-compose -f <ファイル> up -d` で反映する。

| 変数              | 既定値        | 内容                                                                                 |
| ----------------- | ------------- | ------------------------------------------------------------------------------------ |
| `WORKER_MAX`      | `1`           | 同時にダウンロードする最大数                                                         |
| `BROWSER_UI_URL`  | 空            | ログイン画面の URL（`http://<IPアドレス>:8080`）。401 の `login_url` に使う          |
| `SESSION_TIMEOUT` | `900`         | ログイン操作を自動で終了するまでの秒数                                               |
| `TZ`              | `Asia/Tokyo`  | ログイン用ブラウザのタイムゾーン。サーバの外向き IP の所在地に合わせる               |
| `BROWSER_LANG`    | `ja,en-US,en` | ログイン用ブラウザの言語                                                             |

次の値は `.env` では変わらない。変えるときは `<ファイル>` の `dispatcher` の `environment` を編集する（無い項目は書き足す）。

| 変数                     | 既定値           | 内容                                                         |
| ------------------------ | ---------------- | ------------------------------------------------------------ |
| `RETRY_COUNT`            | `5`              | 失敗したジョブを自動で実行する上限の回数                     |
| `REDIS_TTL`              | `604800`（7 日） | ジョブの記録を残す秒数                                       |
| `DISPATCH_SCAN_INTERVAL` | `30`             | ジョブの有無を定期的に確かめる間隔（秒）                     |
| `STOP_GRACE`             | `20`             | 停止時に、yt-dlp の終了を待つ秒数                            |
| `UPDATE_INTERVAL`        | `21600`（6 時間）| yt-dlp の新版を確かめる間隔（秒）                            |
| `KEEP_VERSIONS`          | `2`              | 残しておく yt-dlp の版の数                                   |

## 公開範囲

API（5000 / 443）・ログイン画面（8080）・Redis Insight（5540）には認証が無い。到達できる人は誰でも操作できるため、LAN の中だけで使う。

- API の `options` には、任意のコマンドを実行できる yt-dlp のオプションも渡せる。信頼できない相手が API に届く状態にしない。
- 8080 と 5540 は、外部へ公開しない。Cloudflare Tunnel の対象にも含めない。
- `cookies/` の中身はパスワードと同じ扱いにする。バックアップの置き場所にも注意する。
