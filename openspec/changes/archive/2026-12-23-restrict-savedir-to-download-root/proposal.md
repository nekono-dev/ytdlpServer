# Proposal

## Why

`savedir` は `\ / ¥ :` などの区切り文字だけを `_` に置き換えており、`..` がそのまま通る。worker は `DOWNLOAD_DIR/<savedir>` に保存するため、`savedir: ".."` で保存先が `DOWNLOAD_DIR` の外（親ディレクトリ）になる。API には認証が無いため、到達できる誰もが保存先を外へ向けられる（`baseline-existing-specs` の design.md「観察した課題」1）。

## What Changes

- API は、正規化後の `savedir` が `.` または `..`（またはそれだけで構成される値）になる場合、HTTP 400 で拒否する。
- worker は、保存先の `.`・`..` を解消した結果が `DOWNLOAD_DIR` の配下でなければ、ジョブを失敗として記録し、ディレクトリを作成しない（API を通らない既存のキューのジョブへの備え）。
- 通常の `savedir`（区切り文字を `_` に置き換える既存の挙動）は変えない。

## Capabilities

### New Capabilities

<!-- なし -->

### Modified Capabilities

- `download-api`: 「保存先ディレクトリ名の正規化」に、`.` / `..` の拒否を加える（ADDED の要件として追加。既存要件は変えない）。
- `job-processing`: 保存先が `DOWNLOAD_DIR` の外になるジョブを実行しない要件を追加する（ADDED）。

## Impact

- コード: `apiServer/src/main.py`（`parse_request`）、`workerServer/src/function.py`（`output_target`）。
- テスト: `tests/test_api.py`、`tests/test_worker.py` に場面を追加。
- 前提: `baseline-existing-specs` をアーカイブして主仕様（`download-api`・`job-processing`）ができていること。
