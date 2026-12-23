# download-api Specification

## Purpose

API サーバが外部へ公開する HTTP の入口（ダウンロード要求・予約・再試行・プロファイル一覧）の入力、検証、応答を定める。現行の実装の挙動を書き起こしたもの。

## Requirements

### Requirement: リクエスト項目の検証
`POST /download` と `POST /schedule` は、JSON の本文を同じ規則で検証しなければならない（SHALL）。`url` は空でない文字列が必須。`options`・`savedir`・`namefield`・`auth_profile` は省略でき、指定する場合は文字列でなければならない。違反は HTTP 400 と `{"message": ...}` で返す。

#### Scenario: url が無い
- **WHEN** `url` を含まない本文を `/download` に POST する
- **THEN** HTTP 400 を返し、ジョブは作られない

#### Scenario: 本文が JSON として読めない
- **WHEN** JSON として解釈できない本文を送る
- **THEN** HTTP 400 を返す（このときの本文は `{"message": ...}` 形式ではなく HTML）

#### Scenario: options が文字列でない
- **WHEN** `options` に配列を指定して POST する
- **THEN** HTTP 400 を返す

#### Scenario: options の分割
- **WHEN** `options` に `"--format bv*+ba/best --merge-output-format mp4"` を指定する
- **THEN** 空白区切りで引数の並びに分割され、yt-dlp へ渡される

### Requirement: 認証関連オプションの拒否
`options` に認証情報・cookie を指定するオプションが含まれる場合、API は受け付けず HTTP 400 を返さなければならない（SHALL）。対象は `--cookies`、`--cookies-from-browser`、`--username`、`--password`、`--twofactor`、`--netrc`、`--netrc-location`、`--netrc-cmd`、短縮形 `-u` / `-p` / `-n`（値を連結した形 `-uNAME` を含む）。

#### Scenario: 長い形式のオプション
- **WHEN** `options` に `--cookies=/tmp/x.txt` を含めて POST する
- **THEN** HTTP 400 を返し、メッセージに「auth_profile を使うこと」が示される

#### Scenario: 短縮形
- **WHEN** `options` に `-p secret` を含めて POST する
- **THEN** HTTP 400 を返す

### Requirement: 保存先ディレクトリ名の正規化
`savedir` は、Unicode を NFC に揃え、`\ / ¥ : * ? " < > |` を `_` に置き換え、全角空白を除いて連続する空白を 1 つにまとめ、前後の空白を除いた値として扱わなければならない（SHALL）。

#### Scenario: 禁止文字を含む savedir
- **WHEN** `savedir` に `a/b:c` を指定する
- **THEN** ジョブの `savedir` は `a_b_c` になる

### Requirement: namefield による保存名の指定
`namefield` が空でない場合、API は yt-dlp の `%(key)s` 形式のテンプレートを、解析で得た各動画の情報で展開し、保存ファイル名（拡張子を除く）としなければならない（SHALL）。展開に使うキーが動画の情報に無い場合、または結果が空になる場合は HTTP 400 を返す。空白だけの `namefield` は未指定として扱う。

#### Scenario: テンプレートの展開
- **WHEN** `namefield` に `%(title)s-%(id)s` を指定し、解析結果が title=`T`、id=`X` を持つ
- **THEN** ジョブの保存名は `T-X` になる

#### Scenario: 存在しないキー
- **WHEN** `namefield` に動画の情報に無いキーを含むテンプレートを指定する
- **THEN** HTTP 400 を返し、メッセージに足りないキー名と何件目の動画かが含まれる

#### Scenario: 同じ名前が重複する
- **WHEN** プレイリストの複数の動画が同じ展開結果になる
- **THEN** 2 件目以降は名前の末尾に `-2`、`-3` のように連番が付く

### Requirement: 解析してジョブを投入する
`POST /download` は、受け付けた時点で yt-dlp により URL を解析し（`--flat-playlist`）、動画ごとに 1 件のジョブを Redis のキューへ追加しなければならない（SHALL）。成功時は HTTP 200 と `{"message": "Request accepted."}` を返す。ジョブの `options` には、ユーザが指定した値をそのまま保持する。解析時は `--no-playlist` を取り除いて実行する。

#### Scenario: プレイリスト
- **WHEN** 3 本の動画を含むプレイリスト URL を POST する
- **THEN** 3 件のジョブがキューへ追加され、それぞれに一意な `id` が付く

#### Scenario: 同じ URL を続けて投入する
- **WHEN** 同じ URL と同じ名前で 2 回 POST する
- **THEN** 2 回のジョブの `id` は異なる（記録が衝突しない）

#### Scenario: worker への通知
- **WHEN** ジョブをキューへ追加した
- **THEN** dispatcher へ起床の合図（Redis の pub/sub `ytdlp:events`）を送る。通知に失敗してもリクエストの結果は変えない

### Requirement: YouTube の既定クライアント
yt-dlp へ渡す引数に YouTube 向けの `--extractor-args` が無い場合、API は `youtube:player_client=default,mweb` を補わなければならない（SHALL）。利用者が `youtube:` の引数を指定していて `player_client=` を含まない場合は `;player_client=default,mweb` を追記し、含む場合は利用者の指定を保つ。

#### Scenario: 指定が無い
- **WHEN** `options` に `--extractor-args` が無い
- **THEN** 解析時に `--extractor-args youtube:player_client=default,mweb` が加わる

#### Scenario: 利用者が player_client を指定
- **WHEN** `options` に `--extractor-args youtube:player_client=web` を含める
- **THEN** その値がそのまま使われ、既定値は追記されない

### Requirement: 解析失敗時の応答
解析が失敗した場合、API はジョブを作らず、原因ごとに応答しなければならない（SHALL）。ログイン要求は HTTP 401（cookie-profiles を参照）。yt-dlp の失敗は HTTP 400 と `{"message": "yt-dlp probe failed; requested a yt-dlp update check."}` を返し、dispatcher へ yt-dlp の新版確認を依頼する。それ以外の予期しない例外は HTTP 500 とする。キューへの追加に失敗した場合も HTTP 500。

#### Scenario: yt-dlp が失敗する
- **WHEN** yt-dlp がログイン要求以外の理由で非 0 で終了する
- **THEN** HTTP 400 を返し、`check_update` を dispatcher へ通知する。API プロセスは再起動しない

### Requirement: 予約の登録と一覧
`POST /schedule` は、解析をせず、検証済みの要求（`url`・`options`・`savedir`・`namefield`・`auth_profile`）を Redis の予約リスト（`ytdlp:requests`）の末尾へ追加し、HTTP 200 と `{"message": "Request scheduled."}` を返さなければならない（SHALL）。`GET /schedule` は予約を登録順に配列で返し、`options` は含めない。

#### Scenario: 予約の登録
- **WHEN** 有効な本文を `/schedule` に POST する
- **THEN** 予約が 1 件増え、ジョブはまだ作られない

#### Scenario: 予約の一覧
- **WHEN** `GET /schedule` を呼ぶ
- **THEN** 各予約の `url`・`savedir`・`namefield`・`auth_profile` を返し、`options` は返さない。解釈できない予約は読み飛ばす

### Requirement: 予約の一括実行
`POST /download/scheduled` は、予約を先頭から取り出し、それぞれ `/download` と同じ処理で解析・投入しなければならない（SHALL）。本文の `count` は成功させる件数（整数。1 未満は 1 とみなす）または `"all"`。JSON の本文は必須だが、`count` を省略すると全件。`count` が整数でも `"all"` でもない場合は HTTP 400。応答は `{"message": "Processed scheduled requests.", "count": "<成功数>", "failed": "<退避数>"}`（件数は文字列）とする。

#### Scenario: 件数を指定する
- **WHEN** `{"count": 2}` で 5 件の予約に対して呼ぶ
- **THEN** 先頭から成功した 2 件を処理し、残りの 3 件は予約に残る

#### Scenario: 本文が無い
- **WHEN** 本文（`Content-Type: application/json`）なしで呼ぶ
- **THEN** HTTP 415 を返し、予約は処理されない

#### Scenario: ログイン要求で止まる
- **WHEN** 処理中の予約がログイン要求（401 相当）になる
- **THEN** その予約を先頭へ戻し、ログイン要求の 401 応答をそのまま返して処理を止める。予約は削除されない

#### Scenario: 失敗した予約の退避
- **WHEN** 処理中の予約が 401 以外の理由で失敗する
- **THEN** その予約を `ytdlp:requests:failed` へ移し、`failed` を 1 増やし、残りの予約の処理を続ける

### Requirement: 失敗ジョブの再試行の解除
`POST /download/retry` は、`failed` 状態のジョブの `failed_count` を 0 にし、リトライ上限に達していたジョブを再び対象にしなければならない（SHALL）。本文の `ids`（ジョブ id の配列、省略可）が指定された場合は、その id の `failed` ジョブだけを対象にし、省略された場合は `failed` の全ジョブを対象にする。`ids` が文字列の配列でない場合、または本文が JSON のオブジェクトとして読めない場合は HTTP 400。応答は HTTP 200 と、戻したジョブ数 `count`（数値）。1 件以上戻した場合は dispatcher へ起床を通知する。

#### Scenario: 上限に達したジョブを戻す
- **WHEN** `failed_count` が上限に達した failed ジョブがある状態で本文なしで呼ぶ
- **THEN** その `failed_count` は 0 になり、`count` に数えられる

#### Scenario: 同時に worker が取得したジョブ
- **WHEN** 走査の間に worker がそのジョブを `in_progress` へ移した
- **THEN** 空の記録を作り直さず、`count` に数えない

#### Scenario: 指定したジョブだけ戻す
- **WHEN** `{"ids": ["a-1"]}` で呼び、`failed` のジョブが `a-1` と `b-2` の 2 件ある
- **THEN** `a-1` だけ `failed_count` が 0 になり、`count` は 1。`b-2` は変わらない

#### Scenario: 存在しない id
- **WHEN** `failed` に無い id だけ、または空の配列を指定する
- **THEN** HTTP 200 で `count` は 0。何も変わらず、通知もしない

#### Scenario: ids の形式違反
- **WHEN** `{"ids": "a-1"}`（配列でない）を指定する
- **THEN** HTTP 400 を返し、何も変更しない

#### Scenario: 読めない本文
- **WHEN** JSON として解釈できない本文を送る
- **THEN** HTTP 400 を返し、全件の再試行として扱わない

### Requirement: プロファイル一覧
`GET /auth/profiles` は、cookie が保存済みのプロファイルの一覧を返さなければならない（SHALL）。各要素は `profile`・`label`・`domains`・`status`（`valid` または `expired`）・`updated_at`（cookie ファイルの更新時刻、UNIX 秒）・`login_url` を持ち、cookie の中身は含めない。

#### Scenario: cookie の中身を返さない
- **WHEN** プロファイルが保存されている状態で呼ぶ
- **THEN** 応答に cookie の値は含まれない

### Requirement: Redis に接続できない場合の起動
API は、起動時に Redis へ接続できなければプロセスを異常終了させなければならない（SHALL）。環境変数 `DEBUG` が空でない場合に限り、接続できなくても起動する。

#### Scenario: 通常起動で Redis が無い
- **WHEN** `DEBUG` が未設定で Redis へ ping できない
- **THEN** エラーを出力して終了コード 1 で終了する

### Requirement: savedir は保存先ルートの外を指さない
API は、正規化した `savedir` が `.` または `..` の場合（空白を除いた結果が空でなく、これらのどちらかに一致する場合）、HTTP 400 と `{"message": ...}` で拒否しなければならない（SHALL）。ジョブは作らない。

#### Scenario: 親ディレクトリを指す
- **WHEN** `savedir` に `..` を指定して `/download` に POST する
- **THEN** HTTP 400 を返し、ジョブは作られない

#### Scenario: 正規化で `..` になる
- **WHEN** `savedir` に ` .. `（前後に空白）を指定する
- **THEN** HTTP 400 を返す

#### Scenario: `/schedule` でも同じ
- **WHEN** `savedir` に `..` を指定して `/schedule` に POST する
- **THEN** HTTP 400 を返し、予約は登録されない

#### Scenario: 通常の名前
- **WHEN** `savedir` に `a..b` を指定する
- **THEN** 受け付けられ、そのまま `a..b` が使われる
