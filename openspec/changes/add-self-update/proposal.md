# Proposal

## Why

Docker 版で自動で新しくなるのは yt-dlp だけで、ほかの構成要素は、サーバに入って手で更新しないと古いまま残る。main ブランチに入った変更を、関係するコンテナすべてに自動で反映する。加えて、外部のイメージ（ほかの配布元が作ったもの）も、できる限り新しく保つ。

## What Changes

- 更新用コンテナ `updater` を、3 つの compose ファイルすべてに加える。main の新しいコミットを定期的に確かめ、取り込み・ビルド・コンテナの入れ替えまで行う。
- 既定では無効。`.env` に `COMPOSE_PROFILES=auto-update` を書いたサーバだけで動く。無効のとき、`updater` のコンテナは作られない。
- main の最新コミットで CI（GitHub の自動検査）が成功してから取り込み、変更のあったコンテナをすべて新しくする。
- main に変更が無くても、外部のイメージの新版を 1 日 1 回確かめて入れ替える。対象は `pot-provider`・`cloudflare`・`docker-proxy`・`redis-insight`・`redis`。
- `redis` は、同じ大きな版（8 系など）の中だけで新しくする。compose ファイルの指定を `redis` から `redis:8` に変えて固定し、大きな版上げは main でこの指定を変えたときだけ入る。
- `redis` のデータを、名前付きボリューム（コンテナを作り直しても残る保存領域）に置く。今の `redis:8` は、指定しないと作り直しでデータが消えるため。**BREAKING**: この版への最初の更新では、手順どおりに写しを戻さないと、実行待ちと記録が消える。
- `pot-provider` を新しくするときは、対になる yt-dlp の追加部品が入った `api`・`dispatcher` も作り直す。
- ダウンロード・解析・ログイン操作の途中では入れ替えず、終わるのを待つ。
- compose ファイルに書いた手元の変更（保存先など）は残す。main の変更とぶつかるときは、何も変えずに見送る。
- ビルドや起動に失敗したら、元の版に戻す。同じコミットや同じ外部のイメージは、自動では再び試さない。
- 結果はログに残す。

対象外: 画面への表示と操作、画面からの手動更新、main 以外のブランチやタグへの追従、非公開リポジトリ、Windows 版（自前の更新の仕組みがある）、`redis` の自動での大きな版上げ、main に変更が無いときの土台のイメージ（`alpine` など）の追従。

## Capabilities

### New Capabilities
- `self-update`: Docker 版の構成要素を、main ブランチと外部のイメージの新版に自動で合わせる動作。有効にする方法、取り込む条件、入れ替えの時機、失敗したときの復旧

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- `services/updater/`（新規）: 更新用コンテナのイメージとコード
- `docker-compose.yml`・`docker-compose.nginx.yml`・`docker-compose.cloudflare.yml`: `updater` の追加、`redis` の版の固定とデータの置き場
- `.github/workflows/ci.yml`: テストに使う Redis を、同じ `redis:8` にする
- `.env.template`: 設定の見本
- `tests/`: 単体テストと、実際のコンテナでの確認用スクリプト
- `docs/architecture.md`・`docs/development.md`・`docs/manual/operation.md`・`install.md`・`install_en.md`: 仕組み、設定、安全面の説明
- 安全面: 有効にしたサーバでは、`updater` がホストの root と同等の権限を持つ。また、main に入った内容と、外部の配布元の新版が、確認なしに動く。外部のイメージは CI を通らず、入れ替え後の起動の確認だけが歯止めになる
- API・画面・cookie・サイトの設定は変わらない
