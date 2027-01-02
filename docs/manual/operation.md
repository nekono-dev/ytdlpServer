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

## 自動で更新する

main ブランチの新しい版と、外部のイメージ（Redis や cloudflared など、ほかの配布元が作ったもの）の新しい版に、自動で合わせられる。既定では無効。yt-dlp は、この設定によらず自動で更新される。

> **注意**: 有効にすると、更新用のコンテナ `updater` が、このサーバの root と同じ権限を持つ。また、main に入った内容と外部のイメージの新しい版が、確認なしに動く。外部のイメージは、こちらの検査（CI）を通っていない。

### 有効にする

`git clone` で取得したフォルダの main ブランチで動かしていることが前提。初めてのときは、先に[手で更新](#新しい版に更新する)しておく（[記録の引き継ぎ](#実行待ちと記録を引き継ぐ最初の-1-回だけ)も、このときに行う）。

1. `.env` に次の 1 行を書く。

   ```sh
   COMPOSE_PROFILES=auto-update
   ```

2. 反映し、ログを見る。

   ```sh
   docker compose -f <ファイル> up -d --build
   docker compose -f <ファイル> logs -f updater
   ```

`main の最新です` か、更新の経過が出れば動いている。自動更新は、設定を `.env` だけから読む。コマンドの前に書いた環境変数（`WORKER_MAX=2 docker compose …` など）は引き継がれない。

### 更新のされ方

| 対象 | 確かめる間隔 | 更新する条件 |
| --- | --- | --- |
| このソフトウェア（main ブランチ） | 10 分 | 最新のコミットが、GitHub の自動の検査に成功している |
| `pot-provider`・`cloudflare`・`docker-proxy`・`redis-insight` | 1 日 | 新しい版が配布されている |
| `redis` | 1 日 | 同じ大きな版（8 系）の新しい版が配布されている |

- ダウンロード・解析・ログイン操作が終わるのを待ってから入れ替える。入れ替えの間、数秒から数十秒は画面につながらない。
- compose ファイルに書いた変更（保存先など）と、`.env`・`cookies/`・`settings/`・記録は残る。
- 新しい版が起動しなければ、元の版に戻す。起動はするが動作がおかしい版は、防げない。

間隔などは `.env` で変えられる。

| 変数 | 既定値 | 内容 |
| --- | --- | --- |
| `SELF_UPDATE_INTERVAL` | `600` | main を確かめる間隔（秒）。300 より短くはならない |
| `SELF_UPDATE_IMAGE_INTERVAL` | `86400` | 外部のイメージを確かめる間隔（秒）。3600 より短くはならない |
| `SELF_UPDATE_MAX_WAIT` | `86400` | ダウンロードが終わるのを待つ上限（秒）。過ぎると中断して入れ替え、後で再び実行する |

### 更新されないとき

`docker compose -f <ファイル> logs updater` で理由を見る。

| ログ | 対処 |
| --- | --- |
| `手元の変更が、main の変更とぶつかります` | 作業フォルダは元のまま。[手で更新](#新しい版に更新する)し、衝突を直す |
| `main ブランチではありません`・`main に無いコミットが…` | main ブランチに切り替える。自分のコミットがあるなら、自動更新は使えない |
| `前に失敗したコミットなので…` | 元の版で動いている。次のコミットが入ると、また試す。待てないときは手で更新する |
| `作業フォルダの外のファイルを使う構成は…` | `-f` と `--env-file` に、`ytdlpServer` のフォルダの中のファイルだけを指定する |

直した後は、最長で 1 時間後にもう一度試す。すぐに試すときは `docker compose -f <ファイル> restart updater` を実行する。

外部のイメージの新しい版で動作がおかしくなったら、compose ファイルの `image:` に、動いていた版を書いて固定する（例: `image: cloudflare/cloudflared:<版>`）。

ビルドの途中のデータ（キャッシュ）は、少しずつ増える。ディスクが足りなくなったら `docker builder prune` で消せる。同じサーバのほかのアプリの分も消えるが、次のビルドが遅くなるだけで害は無い。

### 止める

```sh
docker compose -f <ファイル> --profile auto-update rm -sf updater
```

その後、`.env` の `COMPOSE_PROFILES` の行を消す。行を消すだけでは、動いているコンテナは止まらない。

## 新しい版に更新する

[自動の更新](#自動で更新する)を使わないときや、自動で更新できなかったときは、次のように手で更新する。

```sh
git stash        # compose ファイルに書いた変更（保存先など）をよけておく
git pull
git stash pop    # 変更を戻す
docker compose -f <ファイル> up -d --build --remove-orphans
```

- 実行中のダウンロードは中断され、後で再び実行される。無いときに行うとよい。
- この自動更新の仕組みが無かった版からの更新では、先に[記録を引き継ぐ](#実行待ちと記録を引き継ぐ最初の-1-回だけ)準備をする。
- `git stash pop` で衝突（CONFLICT）と出たら、compose ファイルを開き、自分の変更が残るように直す。

### 取得元を nlabo-org に切り替える（最初の 1 回だけ）

配布元が `nekono-dev/ytdlpServer` から [`nlabo-org/ytdlpServer`](https://github.com/nlabo-org/ytdlpServer) に移った。前の配布元は更新されない。2 つは Git の履歴がつながっていないため、`git pull` と自動の更新では移れない。次のように手で切り替える。

取得元が前のままかは、`git remote get-url origin` で分かる。

```sh
docker compose -f <ファイル> stop updater   # 自動の更新を使っているときだけ
git stash                                   # compose ファイルに書いた変更（保存先など）をよけておく
git remote set-url origin https://github.com/nlabo-org/ytdlpServer.git
git fetch --no-tags origin
git reset --hard origin/main                # 新しい配布元の内容に合わせる
git stash pop                               # 変更を戻す
docker compose -f <ファイル> up -d --build --remove-orphans
```

- compose ファイルに書いた変更と、`.env`・`cookies/`・`settings/`・記録は残る。自分で作ったコミットは `main` から外れるため、先に別のブランチに残す。
- `git stash` で `No local changes to save` と出たら、`git stash pop` は実行しない。
- 自動の更新は、切り替えた後の取得元を見る。

### 実行待ちと記録を引き継ぐ（最初の 1 回だけ）

Redis のデータの置き場を、コンテナを作り直しても残る `redis-data` に変えた。それより前の版からの更新では、何もしないと**実行待ちと記録が消える**（動画・ログイン・サイトの設定は残る）。残すときは、`git pull` の前に写しを取る。

```sh
docker compose -f <ファイル> exec redis redis-cli save
docker compose -f <ファイル> cp redis:/data/dump.rdb ./redis-backup.rdb
```

上の手順で更新した後に、写しを戻す。

```sh
docker compose -f <ファイル> stop redis
docker compose -f <ファイル> cp ./redis-backup.rdb redis:/data/dump.rdb
docker compose -f <ファイル> start redis
docker compose -f <ファイル> restart api dispatcher
rm redis-backup.rdb
```

Redis は 8 系に固定した。7 系以前で動いていた場合は 8 系に上がり、更新の後のデータは 7 系では読めない。

### v1.3.1 以前から更新する

操作画面が無かった版（v1.3.1 以前）からの更新では、次の点も変わる。

- `--remove-orphans` を必ず付ける。使わなくなった `nginx` のコンテナが残ると、443 番がふさがる。
- cookie を保存する画面は、操作画面の「サイト」に移った。`cookies/` の中身はそのまま使える。
- Cloudflare Tunnel の構成では、トークンを compose ファイルではなく `.env` に書く。Cloudflare の画面で設定した行き先（`http://api:5000` や `https://nginx` など）も `http://web:80` に変える（[Tunnel をつなぐ](cloudflare.md#2-tunnel-をつなぐ)）。

## 削除する

```sh
docker compose -f <ファイル> --profile auto-update down --volumes --rmi local
```

コンテナ、実行待ちと記録、このソフトウェアのイメージが消える。動画と、`cookies/`・`settings/` は残る。
保存したログインも消すときは、`ytdlpServer` のフォルダごと削除する。保存先をこのフォルダの中にしている場合は、先に動画を移す。
