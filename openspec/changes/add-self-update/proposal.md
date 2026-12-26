# Proposal

## Why

Docker 版では、yt-dlp は自動で新しくなるが、ytdlpServer 自体はサーバに入って手でコマンドを打たないと新しくならない。main ブランチに入った変更を、サーバが自動で取り込めるようにする。

## What Changes

- 更新用コンテナ `updater` を、3 つの compose ファイルすべてに加える。main の新しいコミットを定期的に確かめ、取り込み・ビルド・コンテナの入れ替えまで行う。
- 既定では無効。`.env` に `COMPOSE_PROFILES=auto-update` を書いたサーバだけで動く。無効のとき、`updater` のコンテナは作られない。
- main の最新コミットで CI（GitHub の自動検査）が成功してから取り込む。
- ダウンロード・解析・ログイン操作の途中では入れ替えず、終わるのを待つ。
- compose ファイルに書いた手元の変更（保存先など）は残す。main の変更とぶつかるときは、何も変えずに見送る。
- ビルドや起動に失敗したら、元の版に戻す。同じコミットは自動では再び試さない。
- 結果はログに残す。

対象外: 画面への表示と操作、画面からの手動更新、main 以外のブランチやタグへの追従、非公開リポジトリ、Windows 版（自前の更新の仕組みがある）、Redis など外部のイメージの更新。

## Capabilities

### New Capabilities
- `self-update`: Docker 版の ytdlpServer 自体を、main ブランチに自動で合わせる動作。有効にする方法、取り込む条件、入れ替えの時機、失敗したときの復旧

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- `services/updater/`（新規）: 更新用コンテナのイメージとコード
- `docker-compose.yml`・`docker-compose.nginx.yml`・`docker-compose.cloudflare.yml`: `updater` の追加
- `.env.template`: 設定の見本
- `tests/`: 単体テストと、実際のコンテナでの確認用スクリプト
- `docs/architecture.md`・`docs/development.md`・`docs/manual/operation.md`・`install.md`・`install_en.md`: 仕組み、設定、安全面の説明
- 安全面: 有効にしたサーバでは、`updater` がホストの root と同等の権限を持つ。また、main に入った内容が確認なしに動く
- API・画面・保存済みのデータは変わらない
