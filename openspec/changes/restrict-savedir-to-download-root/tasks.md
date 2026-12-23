# Tasks

前提: `baseline-existing-specs` をアーカイブ済みであること。

## 1. API

- [x] 1.1 `apiServer/src/main.py` の `parse_request` で、正規化後の `savedir` が `.` / `..` なら `ParameterError` にする。`tests/test_api.py` に「`..`・` .. `・`a..b`、`/schedule` でも同じ」の場面を追加し、`python3 -m unittest tests.test_api` が通ることを確認する

## 2. worker

- [x] 2.1 `workerServer/src/function.py` の `output_target` で、`.`・`..` を解消した保存先が `DOWNLOAD_DIR` の配下でなければ例外にし、`main.py` でジョブを失敗として記録する（ディレクトリは作らない）。`tests/test_worker.py` に場面を追加し、通ることを確認する

## 3. 確認

- [x] 3.1 検証サーバで `savedir: ".."` が 400、通常の `savedir` が従来どおり保存されることを `curl` で確認し、`README.md` の `savedir` の説明に `.`/`..` が使えない旨を追記する
