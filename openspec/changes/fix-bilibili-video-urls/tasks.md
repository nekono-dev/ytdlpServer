# Tasks

## 1. URL と User-Agent

- [ ] 1.1 `services/common/ytdlp_options.py` に、言語の部分を取り除く処理と、対象の URL に `--add-headers User-Agent:yt-dlp` を前に付ける処理を足す。`tests/test_options.py` で、言語付き・`p` の指定・http(s) の省略・短縮 URL・投稿者のページ・番組・似た名前の別サイトを確かめる
- [ ] 1.2 `services/api/src/function.py` の解析で使う。`tests/test_api.py` で、コマンドの URL と、利用者のオプションが後に来ることを確かめる
- [ ] 1.3 `services/worker/src/function.py` の保存で使う。`tests/test_worker_runtime.py` で、言語付きの URL のまま残ったジョブでも、書き換えた URL で実行されることを確かめる

## 2. 表示と文書

- [ ] 2.1 `services/web/src/app.js` の自動で付くオプションの表示に足す。サーバのコードとの一致を見る単体テストと、320px・390px の幅で欠けないことを見る e2e が通る
- [ ] 2.2 `docs/manual/download.md` の「自動で付くオプション」と、`docs/manual/troubleshooting.md` に 412 の説明を足す。オプションの値を引用符で囲まないこと（空白で区切るだけで、引用符も値になる）も書く。`tests/test_docs.py` が通る

## 3. 全体の確認

- [ ] 3.1 Python のテスト、e2e、書式の検査をすべて通す
- [ ] 3.2 検証サーバで Docker 版を起動し、報告された 2 本を言語付きの URL のまま送り、動画が最後まで保存されることを確かめる。`b23.tv` と、直す前に失敗した記録の再試行も確かめる
- [ ] 3.3 Bilibili の cookie がある環境で同じ動画を保存できることを確かめる。用意できなければ、未確認と報告する
