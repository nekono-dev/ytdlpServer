# ytdlp-self-update Specification

## Purpose

yt-dlp 本体を、GitHub の公式リリースから dispatcher が自動で最新へ更新する仕組みを定める。取得・検証・切り替えの手順と、確認の頻度、失敗時の扱いを含む。現行の実装の挙動を書き起こしたもの。

## Requirements

### Requirement: 配布物の選択
更新は、`YTDLP_REPO`（既定 `yt-dlp/yt-dlp`）の GitHub Releases にある公式バイナリを使わなければならない（SHALL）。実行環境が glibc なら `yt-dlp_linux`、musl なら `yt-dlp_musllinux` を使い、x86_64 以外の aarch64 / arm64 では末尾に `_aarch64` を付ける。それ以外のアーキテクチャは更新を失敗とする。

#### Scenario: Alpine (musl) の x86_64
- **WHEN** musl の環境で x86_64 の更新を行う
- **THEN** `yt-dlp_musllinux` を取得する

#### Scenario: 未対応のアーキテクチャ
- **WHEN** アーキテクチャが x86_64・amd64・aarch64・arm64 のいずれでもない
- **THEN** 更新は失敗として記録され、現行の版が使われ続ける

### Requirement: 最新版の判定
最新の版は、`https://github.com/<repo>/releases/latest` へのリダイレクト先のタグ名から求めなければならない（SHALL。GitHub API は使わない）。導入済みの版（`<導入先>/current/yt-dlp --version`）がタグと一致していれば、更新しない。

#### Scenario: 最新を使用中
- **WHEN** 導入済みの版が最新のタグと同じ
- **THEN** 取得は行わず、確認時刻だけを記録する

### Requirement: 検証と原子的な切り替え
新版は、バイナリと `SHA2-256SUMS` を取得し、チェックサムが一致した場合に限り導入しなければならない（SHALL。署名の検証は行わない）。導入後に `--version` がタグと一致することを確認し、`<導入先>/current` のシンボリックリンクを原子的に付け替える。途中で失敗した場合は `current` を変えない。取得途中のファイルは必ず削除する。

#### Scenario: チェックサム不一致
- **WHEN** 取得したバイナリのチェックサムが `SHA2-256SUMS` に無い
- **THEN** `current` は変わらず、失敗が記録される

#### Scenario: 切り替え中の実行
- **WHEN** 更新の最中に worker や API が yt-dlp を起動する
- **THEN** 古い版か新しい版のどちらかの完全なバイナリが使われる

### Requirement: 古い版の整理
導入先の `versions/` には、現行を含めて直近 `KEEP_VERSIONS`（既定 2）個の版を残し、それより古いものは削除しなければならない（SHALL）。

#### Scenario: 3 つ目の版を導入
- **WHEN** `KEEP_VERSIONS=2` で 3 つ目の版を導入した
- **THEN** 最も古い版のディレクトリが削除される

### Requirement: 確認の頻度
dispatcher は、確認の記録が無ければ起動時に直ちに確認し、記録があれば前回の確認から `UPDATE_INTERVAL`（既定 6 時間）が経つごとに確認しなければならない（SHALL）。直前の確認が失敗していた場合は `UPDATE_RETRY_INTERVAL`（既定 30 分）で再試行する。確認の結果（`checked_at`・`current`・`updated_at`・`last_error`・`error_at`）は Redis の `ytdlp:updater` に記録する。

#### Scenario: 間隔内の再起動
- **WHEN** 前回の成功した確認から 1 時間後に dispatcher を再起動する
- **THEN** 起動時には確認せず、間隔が経つまで待つ

#### Scenario: 失敗後の再試行
- **WHEN** 直前の確認がネットワークエラーで失敗した
- **THEN** 6 時間を待たず、30 分後に再び確認する

### Requirement: 要求による確認
API が `check_update` を発行した場合、dispatcher は、前回の確認から `UPDATE_COOLDOWN`（既定 30 分）が過ぎていれば直ちに確認しなければならない（SHALL）。過ぎていなければ確認しない。

#### Scenario: 続けて要求された
- **WHEN** 確認の 10 分後に、再び `check_update` を受ける
- **THEN** 確認しない

### Requirement: 更新の失敗は処理を止めない
更新の確認・取得・検証で例外が起きても、dispatcher は停止せず、エラーを Redis に記録して現行の版で処理を続けなければならない（SHALL）。

#### Scenario: GitHub に接続できない
- **WHEN** GitHub への接続がタイムアウトする
- **THEN** `last_error` に内容が入り、ジョブの実行は続く

### Requirement: 初回の版の同梱
API・worker のイメージは、ビルド時に最新の版を `/opt/ytdlp-image` へ導入しなければならない（SHALL）。導入先（共有ボリューム `ytdlp-bin`、`/opt/ytdlp`）が空の間は、この同梱版が使われる。取得に失敗した場合はイメージのビルドを失敗させる。実行時の `PATH` は `/opt/ytdlp/current`、`/opt/ytdlp-image/current` の順とする。

#### Scenario: 初回起動
- **WHEN** `ytdlp-bin` ボリュームが空の状態で起動する
- **THEN** 同梱版の yt-dlp が使われ、dispatcher の更新後は新しい版が使われる
