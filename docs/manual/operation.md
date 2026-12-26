# 運用と設定

[使い方の目次](README.md)

`<ファイル>` は、使っている compose ファイルの名前（[使う構成を選ぶ](install.md#使う構成を選ぶ)）。`docker-compose.yml` を使っているときは、`-f <ファイル>` を省ける。

## 日常の操作

```sh
# ログを見る
docker compose -f <ファイル> logs -f

# 再起動する
docker compose -f <ファイル> restart

# 停止する
docker compose -f <ファイル> down
```

## ジョブの状態を見る

画面の「状況」、または [`GET /jobs`](api.md#状況の一覧) で見る。

詳しい記録（yt-dlp の出力の全文など）は、`http://<IPアドレス>:5540`（Redis Insight）で Redis の中身を見る。

| キー                              | 内容                         |
| --------------------------------- | ---------------------------- |
| `ytdlp:intakes:<id>`              | 解析中、または解析に失敗したもの |
| `ytdlp:queue`                     | 実行待ち                     |
| `ytdlp:jobs:in_progress:<ジョブ id>` | 実行中                       |
| `ytdlp:jobs:completed:<ジョブ id>`   | 完了                         |
| `ytdlp:jobs:failed:<ジョブ id>`      | 失敗（`error` に理由が入る） |

記録は 30 日で消える（`REDIS_TTL`）。[画面](webui.md#記録を消す)と [API](api.md#記録を消す) で、先に消すこともできる。

## 設定

`<ファイル>` と同じ場所の `.env` に書いて（見本の `.env.template` を写して作る）、`docker compose -f <ファイル> up -d` で反映する。

| 変数              | 既定値        | 内容                                                                                 |
| ----------------- | ------------- | ------------------------------------------------------------------------------------ |
| `WORKER_MAX`      | `1`           | 同時にダウンロードする最大数                                                         |
| `REDIS_TTL`       | `2592000`     | 受け付け・完了・失敗の記録を残す秒数（既定は 30 日）。変える前の記録の期限は変わらない |
| `BROWSER_UI_URL`  | 空            | 画面の URL（`http://<IPアドレス>:8080`）。401 の `login_url` に使う          |
| `SESSION_TIMEOUT` | `900`         | ログイン操作を自動で終了するまでの秒数                                               |
| `TZ`              | `Asia/Tokyo`  | ログイン用ブラウザのタイムゾーン。サーバの外向き IP の所在地に合わせる               |
| `BROWSER_LANG`    | `ja,en-US,en` | ログイン用ブラウザの言語（操作画面の言語とは別）                                     |
| `CLOUDFLARE_TUNNEL_TOKEN` | 空    | Cloudflare Tunnel のトークン（Cloudflare Tunnel の構成だけで使う）                   |

次の値は `.env` では変わらない。変えるときは、`INTAKE_WORKERS` は `api`、それ以外は `<ファイル>` の `dispatcher` の `environment` を編集する（無い項目は書き足す）。

| 変数                     | 既定値           | 内容                                                         |
| ------------------------ | ---------------- | ------------------------------------------------------------ |
| `INTAKE_WORKERS`         | `2`              | 画面などから受け付けた URL を、同時に解析する数              |
| `RETRY_COUNT`            | `5`              | 失敗したジョブを自動で実行する上限の回数                     |
| `DISPATCH_SCAN_INTERVAL` | `30`             | ジョブの有無を定期的に確かめる間隔（秒）                     |
| `STOP_GRACE`             | `20`             | 停止時に、yt-dlp の終了を待つ秒数                            |
| `UPDATE_INTERVAL`        | `21600`（6 時間）| yt-dlp の新版を確かめる間隔（秒）                            |
| `KEEP_VERSIONS`          | `2`              | 残しておく yt-dlp の版の数                                   |

## 公開範囲

画面と API（8080 / 5000 / 443）・Redis Insight（5540）には認証が無い。到達できる人は誰でも操作できるため、LAN の中だけで使う。

- API の `options` に指定できるものは限っている（[使えるオプション](download.md#使えるオプション)）が、API に届く人は誰でもダウンロードと、保存済みの cookie を使った取得ができる。信頼できない相手が API に届く状態にしない。
- ルータのポートの開放で外部へ公開しない。外部から使うときは、Cloudflare Tunnel と Cloudflare Access を組み合わせ、許した相手だけを通す（[外部から使う](cloudflare.md)）。
- 5540 は、Cloudflare Tunnel の対象に含めない。
- 画面のポートは、別のサイトのページからの操作と、ページへの埋め込みを拒否する。5000 番にこの保護は無い。
- `cookies/` の中身はパスワードと同じ扱いにする。`settings/` も、オプションに書いたパスワードを含むことがある。バックアップの置き場所にも注意する。

## バックアップと復元

設定とログインは、次の 3 つにすべて入っている。どれも秘密を含むため、保管する場所に注意する。

| 対象        | 中身                                                 |
| ----------- | ---------------------------------------------------- |
| `cookies/`  | 保存した cookie と、画面で追加したサイトのログイン先 |
| `settings/` | サイトの設定                                         |
| `.env`      | 環境ごとの設定                                       |

```sh
# 保存する（.env を作っていなければ、最後の .env を外す）
sudo tar czpf ytdlp-backup.tar.gz cookies settings .env
sudo chmod 600 ytdlp-backup.tar.gz

# 戻す
docker compose -f <ファイル> down
sudo tar xzpf ytdlp-backup.tar.gz
docker compose -f <ファイル> up -d
```

動画は保存先のフォルダにそのまま残る。実行待ちと、過去のダウンロードの記録は対象外。

## 新しい版に更新する

yt-dlp は自動で更新される。このソフトウェア自体は、次のように更新する。

```sh
git stash        # compose ファイルに書いた変更（保存先など）をよけておく
git pull
git stash pop    # 変更を戻す
docker compose -f <ファイル> up -d --build --remove-orphans
```

- 実行待ちが無いときに行う。コンテナを作り直すと、実行待ちと記録が消えることがある。
- `git stash pop` で衝突（CONFLICT）と出たら、compose ファイルを開き、自分の変更が残るように直す。

操作画面が無かった版（v1.3.1 以前）からの更新では、次の点も変わる。

- `--remove-orphans` を必ず付ける。使わなくなった `nginx` のコンテナが残ると、443 番がふさがる。
- cookie を保存する画面は、操作画面の「サイト」に移った。`cookies/` の中身はそのまま使える。
- Cloudflare Tunnel の構成では、トークンを compose ファイルではなく `.env` に書く。Cloudflare の画面で設定した行き先（`http://api:5000` や `https://nginx` など）も `http://web:80` に変える（[Tunnel をつなぐ](cloudflare.md#2-tunnel-をつなぐ)）。

## 削除する

```sh
docker compose -f <ファイル> down --volumes --rmi local
```

コンテナ、実行待ちと記録、このソフトウェアのイメージが消える。動画と、`cookies/`・`settings/` は残る。
保存したログインも消すときは、`ytdlpServer` のフォルダごと削除する。保存先をこのフォルダの中にしている場合は、先に動画を移す。
