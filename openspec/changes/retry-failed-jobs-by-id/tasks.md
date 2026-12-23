# Tasks

前提: `baseline-existing-specs` をアーカイブ済みであること（MODIFIED の元になる主仕様が必要）。

## 1. 実装

- [x] 1.1 `apiServer/src/main.py` の `retry_failed_jobs` で、本文の `ids` を検証（文字列の配列でなければ 400、読めない本文も 400）し、指定があればそのキーだけ処理する。`tests/test_api.py` に 場面（全件・指定・存在しない id・形式違反・読めない本文）を追加し、`python3 -m unittest tests.test_api` が通ることを確認する

## 2. ドキュメント

- [x] 2.1 `README.md` に `ids` の指定方法を追記し、記載した `curl` が検証サーバで動くことを確認する
