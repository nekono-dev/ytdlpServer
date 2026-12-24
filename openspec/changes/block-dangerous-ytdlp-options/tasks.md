# Tasks

## 1. 検査の強化

- [ ] 1.1 `check_options` を `services/common/cookies.py` から `services/common/ytdlp_options.py` へ移し、API とテストの参照を直す。既存の単体テストが通ることを確かめる
- [ ] 1.2 design.md「拒否するオプション」の一覧を分類つきで定義し、一覧の全オプションについて、`--name value` と `--name=value`（短い形は `-x value` と `-xvalue`）が拒否されることを単体テストで確かめる
- [ ] 1.3 省略形・まとめた短いオプション・`--` の判定を実装し、仕様「書き方を変えた指定の拒否」と「通常のオプションの受け入れ」の全シナリオを単体テストで確かめる
- [ ] 1.4 応答の文面を分類で分け（cookie プロファイルの案内は認証情報だけ）、値が応答に含まれないことを単体テストで確かめる

## 2. API と worker への適用

- [ ] 2.1 `/download` と `/schedule` が拒否対象に 400 を返し、yt-dlp の起動・キュー・予約に変化が無いことを `tests/test_api.py` で確かめる
- [ ] 2.2 worker が実行直前に検査し、拒否対象のジョブで yt-dlp を起動せず失敗として記録することを `tests/test_worker.py` で確かめる
- [ ] 2.3 `docs/manual/download.md` に使えないオプションと代わりの方法（`namefield`・`savedir`）を書き、`docs/manual/login.md`・`docs/manual/api.md` と `docs/architecture.md` の安全面の記述を実装に合わせる。記載したオプションの例が検査を通ることを確かめる

## 3. 全体の確認

- [ ] 3.1 単体テストと操作画面のテストをすべて実行し、成功を確かめる
- [ ] 3.2 検証サーバで起動し、proposal.md の表の指定がすべて 400 になること、使い方に載せた例でダウンロードできること、Redis に直接積んだ `--exec` つきのジョブが実行されず失敗になることを確かめる
