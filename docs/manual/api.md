# API 一覧

[使い方の目次](README.md)

ポートは 5000（HTTPS の構成では 443）。画面と同じ 8080 番でも呼べる。本文と応答は JSON。使い方の例は[API でダウンロードする](download.md)を参照。

| メソッド | パス                  | 内容                                                                   |
| -------- | --------------------- | ---------------------------------------------------------------------- |
| POST     | `/download`           | URL を解析し、動画ごとのジョブを積む                                   |
| POST     | `/schedule`           | 要求を保存だけする                                                     |
| GET      | `/schedule`           | 保存した要求の一覧（`options` と `module` は含まない）                             |
| POST     | `/download/scheduled` | 保存した要求を実行する。`count` に件数か `"all"`（省略時は全件）。本文は省略できない（全件なら `{}`） |
| POST     | `/download/retry`     | 失敗したジョブを再試行の対象に戻す。`ids` で対象を絞れる（本文は省略可）。完了の id を指定すると[再実行](#完了したジョブの再実行)する |
| GET      | `/jobs`               | [状況の一覧](#状況の一覧)                                              |
| DELETE   | `/jobs/<id>`          | 完了か失敗の[記録を消す](#記録を消す)                                  |
| DELETE   | `/jobs?status=completed` | 完了の[記録をすべて消す](#記録を消す)                               |
| GET      | `/setup/info`         | 通知の手順のページ (`setup.html`) が読む、版の種類と PC の値          |
| GET      | `/setup/ca.crt`       | Windows 版の SSL の発行元の証明書。Docker 版と SSL が無効のときは 404  |
| GET      | `/push/key`           | [通知](#通知)の登録に使う公開鍵                                        |
| GET      | `/push/history`       | 通知の履歴                                                             |
| POST     | `/push/subscriptions` | 端末を通知の宛先に登録する                                             |
| DELETE   | `/push/subscriptions` | 端末の登録を消す                                                       |
| GET      | `/auth/profiles`      | cookie を保存済みのプロファイルの一覧                                  |
| GET      | `/settings`           | [サイトの設定](#サイトの設定)の一覧                                    |
| PUT      | `/settings/default`   | 既定の設定を保存する                                                   |
| PUT      | `/settings/sites/<名前>` | サイトの設定を保存する。無ければ追加する                            |
| DELETE   | `/settings/sites/<名前>` | サイトの設定を消す                                                  |

`/download` と `/schedule` の項目は[リクエストの項目](download.md#リクエストの項目)を参照。

## 応答

| 状況                                   | ステータス | 本文                                                           |
| -------------------------------------- | ---------- | -------------------------------------------------------------- |
| 受け付けた                             | 200        | `message`（一括実行は `count`・`failed`、再試行は `count` も） |
| 解析を待たずに受け付けた（`"async": true`） | 202   | `message`・`id`（一括実行は `count`・`failed`・`ids`）         |
| 項目の誤り、[使えないオプション](download.md#使えるオプション) | 400        | `message` に理由（オプション名だけで、値は含まない）           |
| yt-dlp が URL を解析できない           | 400        | `message`。同時に yt-dlp の新版の確認を依頼する                |
| ログインが必要                         | 401        | [下記](#ログインが必要な場合の応答401)                         |
| サーバ内部のエラー（Redis の停止など） | 500        | `message`                                                      |

200 は「ジョブを積んだ」という意味で、ダウンロードの完了ではない。結果は[ジョブの状態](operation.md#ジョブの状態を見る)で確かめる。

画面と同じポート（8080・443）では、別のサイトのページから送られた変更の要求を 403 で拒否する。ブラウザ以外（curl やショートカット）からの要求は拒否しない。

## 解析を待たずに受け付ける

`/download` と `/download/scheduled` は、解析（yt-dlp が URL の中身を調べる処理）が終わってから応答する。`"async": true` を付けると、待たずに 202 を返し、裏で解析を続ける。大きなプレイリストや、応答の時間に限りがある経路（Cloudflare Tunnel など）で使う。

```sh
curl -H "Content-Type: application/json" -X POST "http://<IPアドレス>:5000/download" \
  -d '{"url": "https://www.youtube.com/watch?v=XXXXXXXXXX", "async": true}'
```

```json
{"message": "Request accepted.", "id": "2166ba94c08b4e599e0f8b411d54fcf9"}
```

- 項目の誤りは、付けないときと同じく、すぐに 400 で返る。
- 結果は[状況の一覧](#状況の一覧)で見る。解析が終わると、この `id` の記録は消え、動画ごとのジョブに変わる。
- 解析の失敗やログインが必要なことも、応答ではなく状況の一覧に出る。`/download/retry` に `id` を指定すると、最初に送った内容でもう一度解析する。
- `/download/scheduled` に付けると、ログインが必要な予約があっても残りの処理が止まらない。
- 付けないときの応答は、今までと変わらない。

## 状況の一覧

```sh
curl "http://<IPアドレス>:5000/jobs"
```

```json
{
  "counts": {"completed": 1},
  "jobs": [
    {
      "id": "jNQXAC9IVRw-ff9ed40d", "status": "completed", "title": "Me at the zoo",
      "url": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "savedir": "unsorted",
      "created_at": 1798174465.8, "finished_at": 1798174490.2,
      "failed_count": 0, "error": "", "error_code": "", "auth_profile": "",
      "thumbnail": "/jobs/thumbnails/0123456789abcdef0123456789abcdef.jpg",
      "progress": null
    }
  ],
  "ttl": 2592000
}
```

| 項目         | 内容                                                                                                    |
| ------------ | ------------------------------------------------------------------------------------------------------- |
| counts       | 状態ごとの件数                                                                                          |
| ttl          | 記録を残す秒数（[`REDIS_TTL`](operation.md#設定)）                                                      |
| status       | `probing`（解析中）・`queued`（待機中）・`in_progress`（実行中）・`failed`（失敗）・`completed`（完了） |
| error        | 失敗の理由。yt-dlp の `ERROR:` の行だけを短くしたもの                                                   |
| error_code   | `login_required`（ログインが必要）・`interrupted`（中断）。それ以外は空                                 |
| progress     | 実行中の[進み具合](#進み具合)。実行中でないときと、まだ分からないときは `null`                      |
| auth_profile | 使ったプロファイル、またはログインが必要なプロファイル                                                  |

- `thumbnail` は、小さくした画像を読むパス。取得する前と、取得できなかったときは空。画像は、ジョブの記録が消えると消える。
- 新しい順。完了は新しい 100 件だけを返す（件数は全体の数）。
- 時刻は 1970 年からの秒数。
- `options` の値は、パスワードを含みうるため返さない。

### 進み具合

実行中の記録の `progress` は次の形。分からない値は `null`。

```json
{"stage": "video", "percent": 62.1, "downloaded": 1477319, "speed": 8400000, "eta": 24}
```

| 項目       | 内容 |
| ---------- | ---- |
| stage      | `video`（映像を取得中）・`audio`（音声を取得中）・`download`（そのほかの取得）・`merge`（映像と音声を結合中）・`finish`（仕上げ中） |
| percent    | 段階ごとの割合（0〜100）。`merge` は 99 まで。全体の量や動画の長さが分からないときは `null` |
| downloaded | 取得した量（バイト） |
| speed      | 取得の速さ（バイト/秒） |
| eta        | 取得の残り時間（秒） |

指定した区間だけの取得（`--download-sections`）などでは、`progress` は `null` のままになる。

## 完了したジョブの再実行

完了したジョブは、`/download/retry` の `ids` に指定すると、同じ URL・オプション・保存先・ファイル名で待機中に戻る。

```sh
curl -H "Content-Type: application/json" -X POST "http://<IPアドレス>:5000/download/retry" \
  -d '{"ids": ["jNQXAC9IVRw-ff9ed40d"]}'
```

- 番号を付けず、前と同じ名前で保存する。取得と変換がすべて成功してから、同じ名前のファイルを置き換える。失敗したときは、前のファイルが残る。
- 上書きの間は、前のファイルと新しいファイルの両方の容量が要る。
- 配信元の形式が変わるなどで拡張子が変わると、前のファイルも残る。
- 移動の途中で失敗すると、字幕などの一部だけが新しくなることがある。もう一度実行できる。
- `ids` を省いた呼び出しは、失敗したジョブだけが対象で、完了は変わらない。

## 記録を消す

完了か失敗の記録を、期限を待たずに消す。保存した動画は消えない。

```sh
curl -X DELETE "http://<IPアドレス>:5000/jobs/jNQXAC9IVRw-ff9ed40d"
curl -X DELETE "http://<IPアドレス>:5000/jobs?status=completed"
```

| 状況                                         | ステータス | 本文                                        |
| -------------------------------------------- | ---------- | ------------------------------------------- |
| 消した                                       | 200        | `message`（すべて消すときは、件数の `count` も） |
| `/jobs` に `status=completed` が付いていない | 400        | `message`。何も消えない                     |
| 記録が無い                                   | 404        | `message`                                   |
| 解析中・待機中・実行中                       | 409        | `message`。何も変わらない                   |

- `<id>` は、状況の一覧の `id`。`/` などの記号を含むときは、URL 用に変換する（`/` は `%2F`）。
- 自動の再試行を待っている失敗を消すと、再試行もされない。
- 「すべて消す」は、一覧に出ない 100 件より古い完了も対象にする。

## 通知

ブラウザの通知 (Web Push) の宛先を登録すると、ダウンロードの完了と失敗が、動画ごとに 1 件届く。画面の切り替えが使う入口で、通常は直接呼ぶ必要はない。

| 入口 | 本文 | 応答 |
| --- | --- | --- |
| `GET /push/key` | 無し | 200。`{"key": "<base64url>"}`。端末の登録に使う、送信元の公開鍵 |
| `POST /push/subscriptions` | `{"endpoint": "...", "keys": {"p256dh": "...", "auth": "..."}, "lang": "ja", "completed": true, "failed": true, "relogin": true}` | 201。同じ宛先なら上書きする。`lang` は `ja` か `en`。`completed`・`failed`・`relogin` は受け取る種類で、省くと `true`（ログイン待ちは `failed` に含む。`relogin` はセッション更新の事前通知） |
| `GET /push/history` | 無し | 200。`{"items": [{"kind": "completed", "title": "...", "at": 1798300000}]}`。通知の履歴を新しい順に返す。`kind` は `completed`・`failed`・`login`・`relogin`。`title` は題名（無ければ URL）。ログインの出来事には `profile`（サイト名）が付く。30 日で消え、ジョブの記録を消しても残る |
| `GET /push/relogin-settings` | 無し | 200。`{"sites": [{"name": "...", "label": "...", "enabled": true, "days_before": 3, "time": "09:00"}]}`。サイトごとのセッション更新の通知設定 |
| `PUT /push/relogin-settings/<name>` | `{"enabled": true, "days_before": 3, "time": "09:00"}` | 200。`days_before` は 1〜7、`time` は `HH:MM`（サーバのローカル時刻） |
| `DELETE /push/subscriptions` | `{"endpoint": "..."}` | 200。登録が無くても 200 |

- 宛先は、Apple・Google・Mozilla・Microsoft の通知の配信先の `https` だけを受け付ける。ほかは 400 で、そこへは何も送らない。
- 認証が無いので、この API を使える人は誰でも端末を登録でき、題名を受け取れる。画面の状況の一覧を見られる範囲と同じ。

## サイトの設定

[画面](webui.md#サイトごとに設定する)が使う設定。画面は、URL に合う設定を読み、`/download` の項目に入れて送る。**API を直接呼んだときには適用されない。**

```sh
curl -H "Content-Type: application/json" -X PUT "http://<IPアドレス>:5000/settings/sites/example" \
  -d '{"domains": ["example.com"], "options": "-f best", "savedir": "example", "namefield": ""}'
```

- `options`・`savedir`・`namefield` は `/download` と同じ規則で検査する。`domains` は 1 つ以上のホスト名（`https://` などは付けない）。合わなければ 400 と理由を返し、前の設定を残す。
- 名前は英数字・`-`・`_` で 64 文字まで。cookie のプロファイルと同じ名前なら、同じサイトとして 1 件にまとまる。
- `/settings/default` には `domains` が無い。
- `module` は、[モジュール](download.md#モジュールを書く)の JSON を base64 にしたもの。省略するか空なら、標準のモジュールになる。
- 最初からあるサイトの DELETE は 400、設定が無いサイトの DELETE は 404 になる。cookie は消えない。
- 空の項目は、[規定値](webui.md#サイトごとに設定する)で埋めて返す。
- `GET /settings` は `initial`（規定値）・`default`・`sites` を返す。`sites` の 1 件は、上の項目のほかに、`name`・`label`（表示名）・`preset`（最初からあるか）・`login`（`valid` / `expired` / `missing`）・`updated_at`（cookie を保存した時刻）・`start_url`（ログインを始める URL。無ければ `null`）・`standard_module`（標準のモジュール。無ければ `null`）を含む。`module` は base64 ではなく JSON のまま返し、保存したものが無ければ標準のもの、それも無ければ `null` になる。

## ログインが必要な場合の応答（401）

cookie が未指定・未登録・失効しているときは、リクエストの時点で **HTTP 401** が返る。

```json
{
  "error": "login_required",
  "reason": "cookie_expired",
  "auth_profile": "niconico",
  "message": "プロファイル 'niconico' の cookie が無効です。再ログインして cookie を更新してください。",
  "login_url": "http://<サーバのIPアドレス>:8080/?profile=niconico&start_url=https%3A%2F%2Fwww.nicovideo.jp%2F"
}
```

| 項目         | 内容                                                                    |
| ------------ | ----------------------------------------------------------------------- |
| reason       | 下表                                                                    |
| auth_profile | 対象のプロファイル（明示指定、または自動で選んだもの）。無ければ `null` |
| login_url    | 再ログイン用の画面の URL。設定されていなければ `null`                   |

| reason            | 意味                                                                         |
| ----------------- | ---------------------------------------------------------------------------- |
| `cookie_missing`  | ログインが必要だが、対応するプロファイルが無い（新しいサイトとして追加する） |
| `profile_unknown` | プロファイルの cookie が保存されていない                                     |
| `cookie_expired`  | cookie が失効している                                                        |

- cookie を更新すると、サーバを再起動しなくても `valid` に戻る。
- キューに積んだ後で cookie が失効した場合は、ジョブが失敗し、ジョブ情報に `error_code=login_required` が入る。cookie を更新するまで自動リトライはしない。

## プロファイルの一覧

```sh
curl "http://<IPアドレス>:5000/auth/profiles"
```

cookie を保存済みのプロファイルの `profile`（名前）・`label`（表示名）・`domains`・`status`・`updated_at`・`login_url` を返す。`status` は `valid`（有効）か `expired`（失効を検知済み）。cookie の中身は返さない。
