# Tasks

前提: `baseline-existing-specs` をアーカイブ済みであること。

## 1. 現状の固定

- [x] 1.1 3 つの `cookies.py`・`presets.json`、2 つの `with_youtube_defaults` が同一であることを `diff` で確認し、差があれば内容を記録する
- [x] 1.2 `tests/test_cookies.py` の `test_api_worker_copies_identical`（`cookies.py`・`presets.json` の同一性）はすでにある。`with_youtube_defaults` も含め、正本が 1 つであることの検査に置き換え、通ることを確認する

## 2. 一本化

- [x] 2.1 design.md の方式を決めて追記し、`cookies.py`・`presets.json` を一本化する。`python3 -m unittest discover -s tests` が通ることを確認する
- [x] 2.2 `with_youtube_defaults` を一本化し、API と worker が同じ正本を使うことをテストで確認する
- [x] 2.3 3 つの compose で `docker compose build` が成功することを確認する

## 3. 確認

- [x] 3.1 検証サーバで、browser が保存した cookie を API が読めること（`/auth/profiles` が `valid`）を確認する
