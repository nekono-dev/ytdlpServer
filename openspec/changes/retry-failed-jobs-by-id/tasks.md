# Tasks

前提: `baseline-existing-specs` をアーカイブ済みであること（MODIFIED の元になる主仕様が必要）。

## 1. 実装

- [ ] 1.1 `apiServer/src/main.py` の `retry_failed_jobs` で、本文の `ids` を検証（配列でなければ 400、パターン文字を含む id は拒否）し、指定があればそのキーだけ処理する。`tests/test_api.py` に 4 つの場面（全件・指定・存在しない id・形式違反）を追加し、`python3 -m unittest tests.test_api` が通ることを確認する

## 2. ドキュメント

- [ ] 2.1 `README.md` に `ids` の指定方法を追記し、記載した `curl` が検証サーバで動くことを確認する
