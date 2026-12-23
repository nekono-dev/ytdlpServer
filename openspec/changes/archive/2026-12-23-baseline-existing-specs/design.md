# Design

## Context

現在のシステムは Docker Compose で動く 5 つのアプリ（API・dispatcher・worker・browser・Redis）から成る。仕様の根拠は、コード・`tests/`・README だけである。旧 `DEVELOP.md` と `specs/`（spec-driven-development）は削除済みで、Ubuntu インストーラ・LXD・プロセス起動方式（ProcessBackend）も撤去済みのため、仕様には含めない。動作の根拠は現在のツリーのコードとし、旧文書は参考にしない（記述が古い可能性があるため）。

構成の要点（仕様の背景として）:

- `apiServer`（Flask + waitress、5000 番）: 受け付け時に yt-dlp で URL を解析し、動画ごとのジョブを Redis のキュー `ytdlp:queue` へ積む。
- `workerServer`: `dispatcher.py` が常駐し、ジョブがあるときだけ docker-socket-proxy 経由で同じイメージの worker コンテナ（`main.py`）を起動する。worker は 1 件処理して終了する。`updater.py` は dispatcher の別スレッドで yt-dlp を更新する。
- `browserServer`（aiohttp、8080 番）: Xvfb 上の Chromium を CDP で遠隔操作し、cookie を保存する。
- 3 つのアプリは Redis と `./cookies` ボリュームを共有する。

## Goals / Non-Goals

**Goals:**

- 現行の挙動を、外から観察できる単位（HTTP の入出力、Redis のキーと記録、ファイルの置き場、環境変数）で仕様にする。
- 各要件に、テストにできる WHEN / THEN の場面を付ける。
- 既存テストで確かめられている範囲と、そうでない範囲を区別して、改修の前に守るべき部分を明らかにする。

**Non-Goals:**

- コード・設定・compose・Docker イメージの変更（挙動の変更も、リファクタリングも含めない）。
- 「あるべき姿」の仕様化。現行の欠点は仕様に取り込まず、下の「観察した課題」に記録する。
- 操作画面（`index.html`）の見た目・文言・画面内の操作の流れ。画面が呼ぶ HTTP / WebSocket の入口だけを `login-browser` に書く。
- Redis の内部のキー構造の網羅。外から観察できる範囲（ジョブの状態、`ytdlp:events`、予約リスト）に限り、仕様に必要なものだけを書く。
- ユーザ向けの導入手順（README の範囲）。

## Decisions

### 仕様の分け方: 利用者・運用者が区別して使う機能ごと

6 つの能力に分けた。`download-api`（HTTP の入口）、`job-processing`（キュー・dispatcher・worker）、`cookie-profiles`（認証の共通部）、`login-browser`、`ytdlp-self-update`、`deployment-topology`。

- 代替案: アプリ（api / worker / browser）ごとに分ける。→ 却下。cookie は 3 つのアプリに同じコードが置かれ、機能は複数アプリにまたがる。アプリ単位にすると、同じ要件を重複して書くことになり、将来 3 つの複製を共通化するときに仕様が追随しにくい。
- 代替案: 1 つの大きな仕様にする。→ 却下。変更の差分が読みにくく、広い範囲を「ついでに」触ってしまう。

### 「実装の詳細」ではなく「外から観察できる挙動」を書く

関数名・クラス名は仕様に書かない。ただし、Redis のキー名（`ytdlp:queue`、`ytdlp:requests`、`ytdlp:requests:failed`、`ytdlp:events`、`ytdlp:jobs:<status>:<id>`、`ytdlp:queue:dead`）は、運用者が Redis Insight で見て操作する対象（README に記載あり）であり、コンポーネント間の取り決めでもあるため、仕様に含めた。

- 代替案: キー名を書かない。→ 却下。運用（Redis Insight での確認、予約の退避先の把握）に必要な情報が失われる。

### 仕様には「現行の挙動」をそのまま書き、課題は混ぜない

現行の欠点も、挙動である限りは仕様に書く（例: `browser` の入口に認証が無い、ジョブの `options` は元の指定のまま保持される）。ただし、利用者に害のある欠点（下記）は、要件としては固定せず、課題として別に記録する。仕様に書くと、直すこと自体が「仕様の変更（MODIFIED）」になり、意図せず守るべき挙動と誤解されるため。

### 仕様の根拠はコードと既存テストの突き合わせ

書いた要件は、`tasks.md` で、それを検証している既存テスト（`tests/test_*.py`、`tests/e2e/`）と対応づける。対応するテストが無い要件は、仕様の誤りの可能性が高いため、改修の着手前に確認する対象にする。

## 観察した課題（この変更では直さない）

仕様の書き起こし中に気づいた、現行コードの課題。いずれも別の変更で扱う。

1. **`savedir` に `..` を指定できる**: API は `\ / ¥ :` などの区切り文字を `_` に置き換えるが、`..` はそのまま通り、worker の保存先 `DOWNLOAD_DIR/<savedir>` が `DOWNLOAD_DIR` の外（親ディレクトリ）を指す。仕様（`download-api`）には「禁止文字の置き換え」だけを書き、`..` の扱いは書いていない。直す場合は仕様の追加（ADDED）が必要。
2. **同一コードの複製**: `cookies.py` は api・worker・browser に同一内容で 3 つ、`with_youtube_defaults` は api と worker に 2 つある（コメントで「変更時は両方を揃えること」と記されている）。`updater.py` は worker のものを api イメージのビルド時にコピーしている。複製の乖離を検出する仕組みは無い。
3. **API・browser に認証が無い**: 到達できれば誰でもダウンロードの投入・ログイン操作ができる。LAN 内での運用が前提（README に注意書きあり）。
4. **`/download/retry` の対象**: `failed` の全ジョブの `failed_count` を戻すが、ログイン待ちのジョブは、cookie が有効に戻るまで引き続き対象外。ジョブ単位の指定はできない。
5. **`DEBUG` モード**: Redis なしで API が起動するが、`/download` の投入は例外になり HTTP 500 になる（`/schedule` 系は 500 を返す）。仕様では `DEBUG` の挙動を「起動できる」までに留めた。

6. **`options` で任意のコマンドを実行できる**: `--exec` など、yt-dlp のコマンド実行・ファイル書き込み系のオプションは拒否していない。API に認証が無い（課題 3）ため、到達できる利用者は worker コンテナ内でコマンドを実行できる。`-o` で保存先を `DOWNLOAD_DIR` の外へ変える指定は、worker が後ろに付ける `-o` が優先されるため効かないが、`--exec` などでの書き込みは防げない。
7. **禁止オプションの検査を、省略形でくぐれる**: 検査は完全一致のため、yt-dlp が受け付ける省略形（`--netrc-cm`）や、短縮形の連結（`-4u`）は通る。

## Risks / Trade-offs

- **書き起こしの誤り** → 仕様がコードと食い違うと、改修の拠り所として誤誘導になる。`tasks.md` で、要件ごとに既存テストか実機（検証環境）での確認を行い、確認できない要件は理由を記録する。
- **網羅しきれない挙動** → 6 つの能力で、重要な外部挙動を優先した。細かい境界（入力の文字種、Chromium のフラグなど）は、必要になった改修の時点で追加する。
- **README との二重管理** → README には利用者向けの説明が残り、仕様と内容が重なる。仕様を正とし、乖離は README 側を直す（この変更では README に触れない）。
- **アーカイブ後に仕様が固定される** → アーカイブすると、これが主仕様になる。誤りが見つかった場合は、以後の変更で MODIFIED として直す。

## Open Questions

- 課題 1（`savedir` の `..`）を、最初の改修で扱うか。この変更の範囲外のため、アーカイブ後に別の変更として提案する。

## 確認の記録

実施日: 2026-12-20。コミットは `dev/v1.3` の作業時点。

### 自動テスト

- 単体テスト: `python3 -m unittest discover -s tests` は **161 件すべて成功**。依存（redis・aiohttp など）は別の仮想環境に導入して実行した。
- E2E: `npm run test:e2e` は **2 件成功**（プロファイルの選択、保存後の保存状況の更新）。
- `openspec validate baseline-existing-specs --strict` は成功。

### 実機での確認（検証サーバ、基本構成 `docker-compose.yml`）

- 3 つの compose で `docker compose config` を確認。サービス・公開ポート・マウントは仕様と一致。**誤りを 1 件発見・修正**: Cloudflare 構成でも `api` は 5000 番を公開する（仕様は「公開しない」と誤記していた）。
- ビルド・起動し、`GET /download` が 405、`GET /auth/profiles` が `[]`、worker は常駐しないことを確認。
- `download-api`: 必須項目の欠落・型違反（400）、禁止オプション（`--cookies=`・`-p`）、不正なプロファイル名、未保存プロファイル（401 `profile_unknown`、`login_url` は `null`）、予約の登録と一覧（`options` を含まない、`savedir` の正規化 `a/b:c` → `a_b_c`）、`count` 不正（400）、`/download/retry`、解析失敗（400 とメッセージ）が仕様どおり。
- `login-browser`: `GET /`（HTML）、不正本文（400）、プロファイル一覧（プリセット 5 件、`saved_at` が `null`）、プリセット削除（400）、履歴に無い削除（404）、新サイトで URL なし（400）、不正名（400）、`idle` での保存（409）と中止（200）が仕様どおり。
- `job-processing`: キューへ積んだジョブで dispatcher が worker を起動し、保存先ディレクトリを作り、失敗を記録した。`failed_count` は 5（`RETRY_COUNT`）で止まり、`/download/retry` で 0 に戻って再び 5 回まで実行された。worker は終了後に残らない。
- `ytdlp-self-update`: 導入先が空の状態で起動した dispatcher が最新版（2026.12.12）を取得し、`current` を切り替え、api からも同じ版が使われた。`ytdlp:updater` の記録内容は、確認の途中で Redis を全消去したため実機では確認できていない（単体テストで確認済み）。→ 2026-12-23 に実機でも確認した。

### テストが無い要件（既存テストに対応が無い）

- `download-api`: `namefield` の展開・重複の連番・欠落キーの 400、`options` の空白分割、`savedir` の正規化、API 側の YouTube 既定の補い方（worker 側は `test_worker_runtime` にある）、`GET /schedule`、`count` の検証。上記のうち、`savedir` の正規化・`GET /schedule`・`count` の検証は実機で確認した。
- `login-browser`: `DELETE /profiles/{name}` の 400 / 404 は実機で確認した（409 は `test_browser.py` の `cannot_delete_profile_in_use` にある）。
- `deployment-topology`: 自動テストは無い。`docker compose config` と実機で確認した。
- `ytdlp-self-update`: 確認の頻度（6 時間・30 分）は `check_and_update_*` で、`check_update` の間隔は `force_respects_cooldown` で確認されている。

### 次の改修で追加すべきテストの候補

`namefield` の展開と重複、`savedir` の正規化、`options` の分割、`GET /schedule`、`count` の検証、API 側の YouTube 既定、compose 構成の公開ポート（`docker compose config` の出力検査）。

### 起票した課題

- `restrict-savedir-to-download-root`（課題 1: `savedir` の `..`）
- `unify-duplicated-code`（課題 2: 複製の解消）。`tests/test_cookies.py` の `test_api_worker_copies_identical` が、`cookies.py` と `presets.json` の 3 アプリでの同一性をすでに検査している。`with_youtube_defaults` の同一性は検査されていない。
- `retry-failed-jobs-by-id`（課題 4: 再試行の対象指定）
- 課題 3・5（認証なし・`DEBUG` モード）は、方針が決まっていないため起票していない。
- 課題 6・7（`options` の検査）は、アーカイブ前の再検証（2026-12-23）で見つけた。拒否する範囲の方針が必要なため、起票していない。

### アーカイブ前の再検証（2026-12-23）

仕様の断定箇所をコードの実挙動で確かめ、次の誤りを直した: 本文なしの `POST /download/scheduled` は 415（全件処理ではない）、`count` の 1 未満は 1 とみなす、JSON として読めない本文への応答は HTML、`--no-playlist` は「動画とプレイリストの両方を指す URL」でだけ効く、間隔内の再起動では更新を確認しない。`namefield` の展開・重複の連番・欠落キー、API 側の YouTube 既定は、仕様どおりであることを確認した。
