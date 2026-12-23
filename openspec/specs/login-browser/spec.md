# login-browser Specification

## Purpose

サーバ上のブラウザを遠隔操作してログインし、そのサイトの cookie をプロファイルとして保存する画面と、その HTTP / WebSocket の入口を定める。現行の実装の挙動を書き起こしたもの。

## Requirements

### Requirement: 操作画面と入口
`browserServer`（既定ポート 8080、`PORT` で変更可）は、`GET /` で操作画面（HTML）を返し、次の入口を提供しなければならない（SHALL）: `GET /profiles`、`DELETE /profiles/{name}`、`GET /session`、`POST /session`、`POST /session/commit`、`DELETE /session`、`GET /ws`（WebSocket）。エラーは `{"message": ...}` とその HTTP ステータスで返す。これらの入口に認証は無い。

#### Scenario: 不正な本文
- **WHEN** `POST /session` に JSON オブジェクトでない本文を送る
- **THEN** HTTP 400 と `{"message": "Invalid request."}` を返す

### Requirement: プロファイル一覧
`GET /profiles` は、プリセットと履歴の定義を（プリセット、履歴の順に）返し、各要素に cookie の保存時刻 `saved_at`（未保存なら `null`）を付けなければならない（SHALL）。cookie の中身は返さない。

#### Scenario: 未保存のプロファイル
- **WHEN** cookie が保存されていないプロファイルがある
- **THEN** その要素の `saved_at` は `null`

### Requirement: ログイン操作の開始
`POST /session` は `profile`（必須）、`start_url`、`mobile`（`true` のときだけスマートフォン向け）を受け取り、ログイン用のブラウザを起動しなければならない（SHALL）。`profile` が既存の定義にあれば、その開始 URL と対象ドメインを使い `start_url` は無視する。定義に無ければ新しいサイトとして扱い、`start_url` が http/https の URL であることを求め、対象ドメインはその登録ドメイン（例 `account.nicovideo.jp` は `nicovideo.jp`）とする。応答は `state`・`profile`・`remaining`（残り秒）・`mobile`。

#### Scenario: 新しいサイトで URL が無い
- **WHEN** 定義に無い `profile` を `start_url` なしで開始する
- **THEN** HTTP 400 を返し、ブラウザは起動しない

#### Scenario: 不正なプロファイル名
- **WHEN** `profile` が `[A-Za-z0-9_-]{1,64}` に一致しない
- **THEN** HTTP 400 を返す

#### Scenario: ブラウザの起動に失敗
- **WHEN** ブラウザが 30 秒以内に使える状態にならない
- **THEN** HTTP 500 を返し、状態は `idle` に戻る

### Requirement: 同時に 1 件
ログイン操作は同時に 1 件でなければならない（SHALL）。実行中に開始を要求すると HTTP 409 とする。状態は `idle`、`starting`、`running`、`committing` の順に遷移し、`GET /session` で確認できる。

#### Scenario: 実行中の開始
- **WHEN** `running` のときに `POST /session` を呼ぶ
- **THEN** HTTP 409 を返す

### Requirement: 時間切れ
ログイン操作は、開始から `SESSION_TIMEOUT`（秒、既定 900）で自動的に終了しなければならない（SHALL）。終了するとブラウザとその履歴・一時ファイルは破棄され、cookie は保存されない。

#### Scenario: 放置
- **WHEN** 開始から `SESSION_TIMEOUT` 秒が過ぎる
- **THEN** 状態は `idle` に戻り、プロファイルは変わらない

### Requirement: cookie の保存
`POST /session/commit` は、ブラウザの cookie のうち、対象ドメイン（またはそのサブドメイン）のものだけを Netscape 形式へ変換して `<プロファイル>.txt` へ保存し、ブラウザを破棄しなければならない（SHALL）。応答は `profile`・`saved`（保存した cookie 数）・`domains`。HttpOnly の cookie は `#HttpOnly_` を付け、セッション cookie の有効期限は 0 とする。新しいサイトの場合は、保存に成功したら履歴にも追加する。同じプロファイルで保存すると上書きする。

#### Scenario: 対象外の cookie
- **WHEN** ブラウザに対象ドメイン外の cookie がある
- **THEN** それらは保存されない

#### Scenario: cookie が 1 件も無い
- **WHEN** 対象ドメインの cookie が無い状態で保存する
- **THEN** HTTP 422 を返し、ブラウザは破棄せず操作を続けられる

#### Scenario: 実行中でない
- **WHEN** `running` でないときに保存を呼ぶ
- **THEN** HTTP 409 を返す

#### Scenario: 保存に失敗
- **WHEN** cookie の書き込みで例外が起きる
- **THEN** HTTP 500 を返し、ブラウザを破棄して `idle` に戻る

### Requirement: 中止
`DELETE /session` は、cookie を保存せずブラウザを破棄しなければならない（SHALL）。保存中（`committing`）は HTTP 409 とする。コンテナ停止時にも、ブラウザとプロファイルを破棄する。

#### Scenario: 保存中の中止
- **WHEN** `committing` のときに中止を呼ぶ
- **THEN** HTTP 409 を返す

### Requirement: 履歴の削除
`DELETE /profiles/{name}` は、履歴に追加されたサイトの定義と、その cookie を削除しなければならない（SHALL）。プリセットは削除できず HTTP 400、履歴に無ければ HTTP 404、そのプロファイルでログイン操作中なら HTTP 409 とする。

#### Scenario: プリセットの削除
- **WHEN** `DELETE /profiles/youtube` を呼ぶ
- **THEN** HTTP 400 を返し、定義も cookie も残る

### Requirement: 画面の配信と入力
`GET /ws` は、ログイン操作の実行中に限り、ブラウザの画面（JPEG のフレーム）と現在の URL（`{"type": "url", "url": ...}`）を送り、操作画面からの入力（`touch`・`mouse`・`wheel`・`text`・`key`・`nav`・`probe`・`viewport`）をブラウザへ伝えなければならない（SHALL）。実行中でなければ接続を閉じる。未知または不正な入力は無視する。

#### Scenario: 実行中でない接続
- **WHEN** ログイン操作が無い状態で `/ws` に接続する
- **THEN** 接続は直ちに閉じられる

#### Scenario: 英数字の入力
- **WHEN** 64 文字以内の印字可能な ASCII を `text` として送る
- **THEN** 1 文字ずつキーの押下・離上のイベントとして、短い間隔を空けて入力される

#### Scenario: 日本語や長い文字列の入力
- **WHEN** ASCII 以外を含む、または 64 文字を超える `text` を送る
- **THEN** 一括の文字挿入として入力される（最大 10000 文字）

#### Scenario: 外部ログインの新しい画面
- **WHEN** ログイン中に新しいタブ・ポップアップが開く
- **THEN** 表示がそのタブに切り替わる

### Requirement: ブラウザ環境
ブラウザは、画面を持たない Xvfb 上でヘッドありの Chromium として起動しなければならない（SHALL）。言語は `BROWSER_LANG`（既定 `ja,en-US,en`）、タイムゾーンは `TZ` に従う。`TZ` が UTC のままの場合は警告をログに出す。`mobile=true` のときはスマートフォンの User-Agent と、タッチ入力を使う。デバッグ用のポートは、コンテナ内の loopback に限る。

#### Scenario: TZ が UTC
- **WHEN** `TZ` が未設定または UTC のままで開始する
- **THEN** `WARNING: TZ is UTC` がログに出る
