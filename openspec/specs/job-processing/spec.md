# job-processing Specification

## Purpose

キューに積まれたジョブを、dispatcher が必要なときだけ起動する worker で実行し、保存・失敗・再試行・停止・異常終了からの回収までを定める。現行の実装の挙動を書き起こしたもの。

## Requirements

### Requirement: ジョブの状態と記録
ジョブは Redis のハッシュ `ytdlp:jobs:<status>:<id>` に記録しなければならない（SHALL）。`status` は `in_progress`・`completed`・`failed` のいずれかで、状態が変わると記録はキー名ごと移り、元のキーは削除される。記録には `REDIS_TTL`（既定 7 日）の有効期限を付ける。

#### Scenario: 完了
- **WHEN** worker が yt-dlp を正常終了させた
- **THEN** 記録は `ytdlp:jobs:completed:<id>` へ移り、`completed_at` と `output` が入る

#### Scenario: 失敗
- **WHEN** yt-dlp が失敗した
- **THEN** 記録は `ytdlp:jobs:failed:<id>` へ移り、`failed_count` が 1 増え、`error`・`failed_at` が入る

### Requirement: worker は 1 件処理して終了する
worker は起動ごとに、リトライ対象の failed ジョブを優先して 1 件、無ければキューの先頭から 1 件を取り出して実行し、終了しなければならない（SHALL）。どちらも無ければ何もせず正常終了する。

#### Scenario: キューが空
- **WHEN** リトライ対象もキューの要素も無い状態で worker が起動する
- **THEN** 終了コード 0 で終了する

#### Scenario: 解析できないジョブ
- **WHEN** キューから取り出した要素が JSON として読めない、または `id` が無い
- **THEN** `ytdlp:queue:dead` へ退避し、終了コード 0 で終了する

### Requirement: 取り出しの原子性
worker は、キューから取り出したジョブを、自分専用の処理中リスト（`ytdlp:processing:<worker_id>`）へ原子的に移し、`in_progress` の記録を作った後に処理中リストから削除しなければならない（SHALL）。これにより、取り出し直後に worker が落ちてもジョブが失われない。

#### Scenario: 取り出した直後の異常終了
- **WHEN** worker が `in_progress` の記録を作る前に異常終了し、リースが切れる
- **THEN** dispatcher はそのジョブをキューの先頭へ戻す

### Requirement: リトライの条件
failed のジョブは、`failed_count` が `RETRY_COUNT`（既定 5）未満で、かつログイン待ちでない場合に限り、再実行の対象にならなければならない（SHALL）。ログイン待ちとは、`error_code` が `login_required` で、かつ プロファイルが未指定、またはそのプロファイルの cookie が有効でない状態を指す。

#### Scenario: 上限に達した
- **WHEN** failed ジョブの `failed_count` が `RETRY_COUNT` 以上
- **THEN** 自動では再実行されない（`POST /download/retry` で戻すまで）

#### Scenario: cookie を更新した
- **WHEN** `login_required` で失敗したジョブのプロファイルの cookie が `valid` に戻る
- **THEN** そのジョブは再実行の対象になる

#### Scenario: プロファイルが無いログイン要求
- **WHEN** プロファイル未指定で `login_required` により失敗した
- **THEN** 常に再実行の対象外になる

### Requirement: 保存ファイル名の決定と競合回避
worker は、保存先（`DOWNLOAD_DIR/<savedir>`、既定 `/download`）に、拡張子を問わず同じ基本名のファイルが既にある場合、基本名の末尾に ` (1)`、` (2)` と連番を付けて保存しなければならない（SHALL）。決めた名前は Redis に予約し（`SET NX`）、他のジョブと競合させず、同じジョブの再実行でも同じ名前を使う。保存先ディレクトリが無ければ作成する。拡張子は yt-dlp が決める。

#### Scenario: 同名のファイルがある
- **WHEN** 保存先に `動画.mp4` があり、基本名 `動画` のジョブを実行する
- **THEN** 出力は `動画 (1).<拡張子>` になり、既存のファイルは上書きしない

#### Scenario: 同時に同じ名前
- **WHEN** 同じ保存先で同じ基本名の 2 件のジョブが同時に名前を決める
- **THEN** 異なる名前が予約される

### Requirement: yt-dlp の実行
worker は、`yt-dlp --no-progress [--cookies <一時コピー>] <ユーザのオプション(YouTube 既定を補う)> -o <保存先>/<名前>.%(ext)s --no-playlist <url>` の形で実行しなければならない（SHALL）。非 0 終了は失敗とし、標準エラー出力（無ければ標準出力）を失敗の内容として記録する。

#### Scenario: 動画とプレイリストの両方を指す URL
- **WHEN** ジョブの URL が、プレイリスト内の 1 本の動画を指している
- **THEN** `--no-playlist` により、その 1 本だけが保存される

#### Scenario: yt-dlp が無い
- **WHEN** yt-dlp の実行ファイルが見つからない
- **THEN** ジョブは `yt-dlp not found in PATH` で失敗する

### Requirement: ログイン要求による失敗の記録
worker は、yt-dlp の出力がログイン要求と判定される場合、失敗の記録に `error_code=login_required` と、再ログイン用の `login_url`（未設定なら空）を入れなければならない（SHALL）。ジョブにプロファイルがあれば、そのプロファイルを失効扱いにする。プロファイルが無い場合は、URL のサイトに対応するプロファイルの `login_url` を案内する。

#### Scenario: プロファイル付きのジョブ
- **WHEN** `auth_profile=niconico` のジョブが "login required" で失敗する
- **THEN** プロファイル `niconico` が失効扱いになり、`error_code` が `login_required` になる

### Requirement: 停止指示と中断
worker は SIGTERM / SIGINT を受けたら、実行中の yt-dlp へ SIGTERM を送り、`STOP_GRACE`（既定 20 秒）以内に終了しなければ強制終了して、ジョブを `failed` へ `error_code=interrupted` で記録しなければならない（SHALL）。この中断では `failed_count` を増やさない。取得直後に停止指示があった場合は、実行せず同様に中断として記録する。

#### Scenario: 停止しても再試行を消費しない
- **WHEN** 実行中の worker が SIGTERM を受ける
- **THEN** ジョブは `failed` / `interrupted` になり、`failed_count` は変わらず、再実行の対象のまま残る

### Requirement: worker のリースと所有権
worker は起動時に生存を示すリース（`ytdlp:workers:<worker_id>`、TTL `LEASE_TTL` 既定 60 秒）を作り、`HEARTBEAT_INTERVAL`（既定 10 秒）ごとに更新し、終了時に削除しなければならない（SHALL）。リースを `LEASE_TTL` の間更新できなければ、実行中のジョブを中断する。結果を記録する前に、ジョブの `worker_id` が自分であることを確認し、他の worker に回収されていれば記録しない。

#### Scenario: 回収済みのジョブ
- **WHEN** worker が終了する時点で、ジョブの所有者が別の worker になっている
- **THEN** 結果を記録せず、終了コード 0 で終了する

### Requirement: 異常終了したジョブの回収
dispatcher は、リースの無い worker の `in_progress` ジョブを回収し、`failed` / `interrupted`（理由 `worker did not renew its lease (reclaimed)`）として `failed_count` を 1 増やして記録しなければならない（SHALL）。`worker_id` を持たない `in_progress` は、`started_at` から `INPROGRESS_STALE`（既定 6 時間）を超えたときに回収する。

#### Scenario: worker が落ちた
- **WHEN** worker のリースが切れ、そのジョブが `in_progress` のまま残っている
- **THEN** 次の走査でジョブは `failed` へ移り、`failed_count` が 1 増える

### Requirement: dispatcher による worker の起動
dispatcher は、`WORKER_MAX`（既定 1）から実行中の worker 数を引いた空きの範囲で、キューの長さとリトライ対象の数だけ worker コンテナを起動しなければならない（SHALL）。判断は、起床の合図（pub/sub）、worker の終了の検知、`DISPATCH_SCAN_INTERVAL`（既定 30 秒）ごとの走査で行う。dispatcher はジョブの URL・オプションを読まない。

#### Scenario: 空きが 1 でジョブが 3 件
- **WHEN** `WORKER_MAX=1` で worker が 0 個、キューに 3 件ある
- **THEN** worker を 1 つ起動し、終了後に次の worker を起動する

#### Scenario: 起動の合図
- **WHEN** API が `ytdlp:events` へ `queued` を発行する
- **THEN** dispatcher は走査間隔を待たずに評価する

### Requirement: worker の異常終了時の待機
dispatcher は、worker が非 0 で終了した、または起動に失敗した場合、連続失敗回数に応じて次の起動までの待機時間を 5 秒から倍々で増やし、最大 60 秒としなければならない（SHALL）。非 0 終了した worker のリースは直ちに削除し、続く回収で再実行の対象にする。成功終了（0）で連続失敗回数は 0 に戻る。

#### Scenario: 連続失敗
- **WHEN** worker が 3 回連続で非 0 終了する
- **THEN** 待機時間は 5 秒、10 秒、20 秒と増える

### Requirement: 停止時の挙動
dispatcher は SIGTERM / SIGINT を受けたら、実行中の worker コンテナを `STOP_GRACE + 10` 秒の猶予で停止して終了しなければならない（SHALL）。

#### Scenario: dispatcher の停止
- **WHEN** dispatcher が SIGTERM を受ける
- **THEN** 実行中の worker へ停止を依頼し、worker は中断として記録する

### Requirement: 保存先は DOWNLOAD_DIR の配下に限る
worker は、`DOWNLOAD_DIR/<savedir>` の `.`・`..` を解消した結果が、`DOWNLOAD_DIR` 自身でもその配下でもない場合、ディレクトリを作成せず yt-dlp も実行せず、ジョブを失敗として記録しなければならない（SHALL）。

#### Scenario: キューに残っていた不正なジョブ
- **WHEN** `savedir` が `..` のジョブをキューから取り出す
- **THEN** ディレクトリは作られず、ジョブは `failed` になり、失敗の内容に保存先が不正であることが入る

#### Scenario: 配下のシンボリックリンク
- **WHEN** `savedir` が、`DOWNLOAD_DIR` の直下に運用者が置いたシンボリックリンクの名前
- **THEN** 従来どおり、リンク先へ保存される
