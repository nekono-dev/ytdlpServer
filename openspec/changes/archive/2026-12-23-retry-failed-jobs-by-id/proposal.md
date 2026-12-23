# Proposal

## Why

`POST /download/retry` は、`failed` の全ジョブの再試行回数をまとめて戻す。特定のジョブだけを再試行したい場合は、全件が対象になってしまう（`baseline-existing-specs` の design.md「観察した課題」4）。

## What Changes

- `POST /download/retry` が、省略可能な本文 `{"ids": ["<ジョブ id>", ...]}` を受け取り、指定したジョブだけを対象にできるようにする。
- 本文が無い、または `ids` が無い場合は、従来どおり全件を対象にする（**後方互換**）。

## Capabilities

### New Capabilities

<!-- なし -->

### Modified Capabilities

- `download-api`: 「失敗ジョブの再試行の解除」を変更する（MODIFIED）。

## Impact

- コード: `apiServer/src/main.py`（`retry_failed_jobs`）、`tests/test_api.py`、`README.md`。
- 前提: `baseline-existing-specs` をアーカイブ済みであること（MODIFIED の元になる主仕様が必要）。
