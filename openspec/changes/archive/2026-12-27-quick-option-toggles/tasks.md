# Tasks

## 1. リストの扱い

- [x] 1.1 `services/api/src/function.py` の解析で `--no-playlist` を利用者のオプションの前に付け、`without_flag` を消す。`tests/test_api.py` で、自動で付くこと、`--yes-playlist` が後に来ること、値の区切りがずれないことを確かめる
- [x] 1.2 `docs/manual/download.md` に、リストの扱いと自動で付くオプションの一覧を書き、`docs/architecture.md` を直す。`tests/test_docs.py` が通る

## 2. 画面

- [x] 2.1 「オプションを直接書く」欄の薄い文字に、自動で付くオプションを出す。欠けずに読めることを 320px と 390px の幅で、保存されないことを e2e で、サーバのコードとの一致を単体テストで確かめる
- [x] 2.2 「mp4 にまとめる」と「音声だけ保存する」の片方を入れると、もう片方が外れるようにする。両方向、片方を外す操作、直接書いた両方が残ることを e2e で確かめる
- [x] 2.3 `docs/manual/webui.md` と `webui_en.md` に説明を足し、`tests/test_docs.py` が通る

## 3. 全体の確認

- [x] 3.1 Python のテストと e2e をすべて通す
- [x] 3.2 実際の yt-dlp と `probe_and_build_jobs` で、2 本入りのリストを使い、動画とリストを指す URL が 1 件、リストだけの URL と `--yes-playlist` 付きが 2 件になることを確かめる
