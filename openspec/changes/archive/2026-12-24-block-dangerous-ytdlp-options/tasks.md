# Tasks

## 1. 許可リストと検査

- [x] 1.1 `check_options` を `services/common/cookies.py` から `services/common/ytdlp_options.py` へ移し、API とテストの参照を直す。既存の単体テストが通ることを確かめる
- [x] 1.2 design.md「許可するオプション」の一覧を値の数つきで定義し、名前の一致と値の過不足で判定する。仕様「許可したオプションだけの受け入れ」「正式な名前での指定」「値の過不足の検査」の全シナリオを単体テストで確かめる（`-P` の受け入れを確かめている既存のテストは、拒否に直す）
- [x] 1.3 応答の文面を作り（cookie プロファイルの案内はログイン情報のオプションだけ）、値が応答に含まれないことを単体テストで確かめる

## 2. API と worker への適用

- [x] 2.1 `/download` と `/schedule` が許可されない指定に 400 を返し、`/download/scheduled` が更新前の予約を退避し、yt-dlp の起動・キュー・予約に変化が無いことを `tests/test_api.py` で確かめる
- [x] 2.2 worker が実行直前に検査し、許可されない指定を含むジョブで yt-dlp を起動せず失敗として記録することを `tests/test_worker_runtime.py` で確かめる
- [x] 2.3 `docs/manual/download.md` に使えるオプションの一覧と書き方の決まりを載せ、`docs/manual/login.md`・`docs/manual/api.md` と `docs/architecture.md` の安全面の記述を実装に合わせる。記載したオプションの例が検査を通ることを確かめる

- [x] 2.4 `-` で始まる `url` を、受け付け時・予約の実行時・worker の実行直前に拒否し、`tests/test_api.py` と `tests/test_worker_runtime.py` で仕様「オプションとして読まれる URL の拒否」の全シナリオを確かめる。`docs/manual/download.md` と `docs/architecture.md` に書き足す

## 3. 全体の確認

- [x] 3.1 単体テストと操作画面のテストをすべて実行し、成功を確かめる
- [x] 3.2 検証サーバのイメージに入っている yt-dlp と許可リストを照らし合わせ、全オプションの名前と値の数が一致することを確かめる
- [x] 3.3 検証サーバで起動し、proposal.md の表の指定がすべて 400 になること、使い方に載せた例でダウンロードできること、Redis に直接積んだ `--exec` つきのジョブが実行されず失敗になることを確かめる
- [x] 3.4 2.4 の後に全テストを実行し、検証サーバで、`-` で始まる `url` が 400 になること、Redis に直接積んだ該当のジョブと予約が実行されないこと、通常の URL でダウンロードできることを確かめる
