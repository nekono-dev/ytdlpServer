# Tasks

## 1. 1 本だけの指定を効かせる

- [ ] 1.1 `services/api/src/function.py` で `--no-playlist` を取り除くのをやめ、`without_flag` を消す。`tests/test_api.py` の、取り除くことを確かめるテストを、解析のコマンドに残ること、`-f --no-playlist` の値の区切りがずれないことの確認に置き換え、`tests/test_api.py` と `tests/test_options.py` が通る
- [ ] 1.2 `docs/manual/download.md` に、`--no-playlist` の効き方（リストだけを指す URL では全部保存される）を書き、`tests/test_docs.py` が通る

## 2. 画面の切り替え

- [ ] 2.1 `app.js` の `QUICK` に `--no-playlist` を加え、`en.js` に英訳を足す。e2e で入れる・外すを確かめ、`tests/test_i18n.py` が通る
- [ ] 2.2 「mp4 にまとめる」と「音声だけ保存する」の片方を入れると、もう片方が外れるようにする。両方向、片方を外す操作、直接書いた両方が残ることを e2e で確かめる。両方が入る前提の既存の e2e の期待値も直す
- [ ] 2.3 `docs/manual/webui.md` に、切り替えの説明と、同時に使えない組を書き、`tests/test_docs.py` が通る

## 3. 全体の確認

- [ ] 3.1 Python のテストと e2e をすべて通す
- [ ] 3.2 検証サーバで、2 本入りのリストの `watch?v=…&list=…` を、切り替えを入れた場合と外した場合で画面から送り、ジョブが 1 件と 2 件になることを確かめる
