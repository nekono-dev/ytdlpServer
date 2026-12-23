# Proposal

## Why

このリポジトリは yt-dlp でのダウンロード API・ジョブ処理・cookie ログイン用ブラウザ・yt-dlp 自動更新まで育っているが、`openspec/specs/` は空で、振る舞いの根拠が README とコード・テストに散っている（旧 `DEVELOP.md` は削除済み）。今後の改修（v1.3 以降）で「何を変えてよく、何を守るべきか」を判断できるよう、**現在のコードの実際の挙動**を仕様として書き起こし、改修の土台（ベースライン）を作る。

## What Changes

- 現行コードの外から見える挙動を、機能ごとの仕様（`specs/<capability>/spec.md`）として **ADDED** で書き起こす。コードには一切手を入れない（挙動の変更なし）。
- 書き起こしは「現在そうなっていること」だけを対象にし、望ましい姿への変更・新機能は含めない。コードを読んで気づいた課題（保存先の `..` の扱い、cookie 処理の 3 重複など）は仕様にせず、`design.md` の「観察した課題」に記録して、別の変更で扱えるようにする。
- 仕様の根拠をコード・既存テスト（`tests/`）と突き合わせ、裏付けのない記述を入れない。仕様ごとに、既存テストで確認できる範囲と、確認できていない範囲を `tasks.md` で洗い出す。
- アーカイブすると、これらが `openspec/specs/` の主仕様になる。

## Capabilities

### New Capabilities

- `download-api`: API サーバ（`apiServer`）が公開する HTTP の入口。`/download`・`/schedule`・`/download/scheduled`・`/download/retry`・`/auth/profiles` の入力検証、解析（probe）、ジョブ投入、応答。
- `job-processing`: Redis 上のジョブの状態遷移、dispatcher による worker の起動、worker による実行・保存先の名前決定・リトライ・停止・異常終了ジョブの回収。
- `cookie-profiles`: ログインが必要なサイト向けの cookie プロファイル。保存形式、サイトからの自動選択、禁止オプション、失効の判定、ログイン要求（401 / `login_required`）の形。
- `login-browser`: `browserServer` が提供する、ブラウザ操作でログインして cookie を保存する画面と HTTP/WebSocket の入口。セッションの排他・時間切れ・保存対象の絞り込み。
- `ytdlp-self-update`: dispatcher が行う yt-dlp 本体の新版確認・取得・検証・切り替え。
- `deployment-topology`: compose 構成（HTTP / nginx / Cloudflare Tunnel）ごとのサービス構成、公開ポート、共有ボリューム、worker 起動の仕組みと環境変数。

### Modified Capabilities

<!-- 既存の主仕様が無いため、変更する仕様は無い -->

## Impact

- 追加されるのは `openspec/` 配下の文書のみ。アプリケーションのコード・設定・Docker イメージ・compose への影響は無い。
- 対象範囲: `apiServer/`、`workerServer/`、`browserServer/`、`docker-compose*.yml`、`nginx/`。`browserServer/src/index.html`（操作画面）の見た目や文言は対象外とし、画面が呼ぶ HTTP の入口だけを扱う。
- 以降の改修は、この仕様に対する **MODIFIED / ADDED / REMOVED** の差分として提案できるようになる。
