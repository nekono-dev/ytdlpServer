# API 一覧

[使い方の目次](README.md)

ポートは 5000（HTTPS の構成では 443）。本文と応答は JSON。使い方の例は[動画をダウンロードする](download.md)を参照。

| メソッド | パス                  | 内容                                                                   |
| -------- | --------------------- | ---------------------------------------------------------------------- |
| POST     | `/download`           | URL を解析し、動画ごとのジョブを積む                                   |
| POST     | `/schedule`           | 要求を保存だけする                                                     |
| GET      | `/schedule`           | 保存した要求の一覧（`options` は含まない）                             |
| POST     | `/download/scheduled` | 保存した要求を実行する。`count` に件数か `"all"`（省略時は全件）。本文は省略できない（全件なら `{}`） |
| POST     | `/download/retry`     | 失敗したジョブを再試行の対象に戻す。`ids` で対象を絞れる（本文は省略可） |
| GET      | `/auth/profiles`      | cookie を保存済みのプロファイルの一覧                                  |

`/download` と `/schedule` の項目は[リクエストの項目](download.md#リクエストの項目)を参照。

## 応答

| 状況                                   | ステータス | 本文                                                           |
| -------------------------------------- | ---------- | -------------------------------------------------------------- |
| 受け付けた                             | 200        | `message`（一括実行は `count`・`failed`、再試行は `count` も） |
| 項目の誤り、使えないオプション         | 400        | `message` に理由                                               |
| yt-dlp が URL を解析できない           | 400        | `message`。同時に yt-dlp の新版の確認を依頼する                |
| ログインが必要                         | 401        | [下記](#ログインが必要な場合の応答401)                         |
| サーバ内部のエラー（Redis の停止など） | 500        | `message`                                                      |

200 は「ジョブを積んだ」という意味で、ダウンロードの完了ではない。結果は[ジョブの状態](operation.md#ジョブの状態を見る)で確かめる。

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
