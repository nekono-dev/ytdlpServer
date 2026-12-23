# deployment-topology Specification

## Purpose

Docker Compose による構成（サービス、公開ポート、共有ボリューム、worker の起動の仕組み、設定用の環境変数）を定める。現行の `docker-compose*.yml` と `nginx/` の内容を書き起こしたもの。

## Requirements

### Requirement: 共通のサービス構成
3 種類の compose ファイルは、いずれも次のサービスを持たなければならない（SHALL）: `redis`、`pot-provider`（PO Token の提供）、`docker-proxy`、`api`、`dispatcher`、`browser`、`redis-insight`。これらはすべて `restart: always` とする（Cloudflare 構成の `cloudflare` サービスには指定が無い）。`worker` は compose のサービスとして定義せず、dispatcher が必要なときだけコンテナとして起動する。

#### Scenario: worker のサービス
- **WHEN** `docker-compose ps` を実行する
- **THEN** ジョブを処理している間だけ worker のコンテナが現れ、アイドル中は現れない

### Requirement: 構成ごとの入口
入口は構成ごとに次のとおりでなければならない（SHALL）。`docker-compose.yml`: `api` をホストの 5000 番で公開する（HTTP）。`docker-compose.nginx.yml`: `nginx` が 443 番で公開し、`api:5000` へ中継する（`api` はホストへ公開しない）。nginx の設定は、コンテナ内の 80 番を HTTPS へ 301 でリダイレクトするが、compose は 80 番を公開しない。証明書は、起動のたびに生成する自己署名証明書（CN は `SSL_CN`、既定 `localhost`）を使う。`docker-compose.cloudflare.yml`: `cloudflared` がトンネルでつなぐ。`api` は基本構成と同じく、ホストの 5000 番にも公開される。

#### Scenario: HTTP の基本構成
- **WHEN** `docker-compose.yml` で起動し、`GET /download` を送る
- **THEN** `api` が HTTP 405 を返す（README の動作確認）

#### Scenario: nginx 構成
- **WHEN** `docker-compose.nginx.yml` で起動し、ホストの 5000 番へ接続する
- **THEN** 接続できない（443 番のみ）

### Requirement: browser と redis-insight の公開
`browser` はホストの 8080 番、`redis-insight` は 5540 番で公開しなければならない（SHALL）。3 種類のすべての構成で同じとする。`browser` には認証が無いため、利用者は LAN 内に限定し、Cloudflare Tunnel の対象に含めてはならない。

#### Scenario: 認証の無い画面
- **WHEN** 外部から 8080 番へ到達できる
- **THEN** 認証なしでログイン操作を始められる（運用で到達範囲を制限する前提）

### Requirement: 共有ボリュームとマウント
`dispatcher`（と、それが起動する worker）は、保存先（ホストの `/mnt` を `/download` へ）と `./cookies`（`/cookies`）と、yt-dlp の導入先（名前付きボリューム `ytdlp-bin`、`/opt/ytdlp`、読み書き）をマウントしなければならない（SHALL）。`api` は `./cookies` と `ytdlp-bin`（読み取り専用）、`browser` は `./cookies` をマウントする。worker は dispatcher と同じイメージ・マウント・ネットワーク（`volumes_from` と `network_mode=container:`）で起動する。

#### Scenario: cookie の共有
- **WHEN** `browser` が cookie を保存する
- **THEN** `api` と worker が同じ `./cookies` から読める

### Requirement: Docker への最小限のアクセス
`dispatcher` は Docker ソケットを直接持たず、`docker-proxy`（docker-socket-proxy）経由でのみ操作しなければならない（SHALL）。proxy が許可する API は、コンテナの作成・起動・停止・一覧・inspect（`CONTAINERS`）、それらの実行（`POST`）、終了の検知（`EVENTS`）のみで、イメージ・exec・ボリューム・ネットワークの操作は許可しない。ソケットは読み取り専用でマウントする。

#### Scenario: イメージの操作
- **WHEN** dispatcher が Docker のイメージ API を呼ぶ
- **THEN** proxy が拒否する

### Requirement: 設定用の環境変数
運用者は次の環境変数で動作を調整できなければならない（SHALL）。`WORKER_MAX`（同時に動く worker の最大数、既定 1）、`BROWSER_UI_URL`（401 の `login_url` に使う画面の URL、既定は空）、`SESSION_TIMEOUT`（ログイン操作の制限時間、既定 900 秒）、`TZ`（既定 `Asia/Tokyo`）、`BROWSER_LANG`（既定 `ja,en-US,en`）。`dispatcher` には `REDIS_TTL`（604800 秒）と `RETRY_COUNT`（5）が compose で設定される。

#### Scenario: worker の最大数
- **WHEN** `WORKER_MAX=4` で起動する
- **THEN** 同時に最大 4 つの worker コンテナが動く

### Requirement: browser コンテナの実行条件
`browser` コンテナは、共有メモリ 512MB（`shm_size`）と `init: true` を持たなければならない（SHALL）。

#### Scenario: Chromium の安定動作
- **WHEN** ログイン用ブラウザを起動する
- **THEN** 共有メモリ不足にならず、終了した子プロセスが残らない
