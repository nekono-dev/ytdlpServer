# Spec Delta

## ADDED Requirements

### Requirement: 保存先は DOWNLOAD_DIR の配下に限る
worker は、`DOWNLOAD_DIR/<savedir>` を解決した結果が `DOWNLOAD_DIR` の配下でない場合、ディレクトリを作成せず yt-dlp も実行せず、ジョブを失敗として記録しなければならない（SHALL）。

#### Scenario: キューに残っていた不正なジョブ
- **WHEN** `savedir` が `..` のジョブをキューから取り出す
- **THEN** ディレクトリは作られず、ジョブは `failed` になり、失敗の内容に保存先が不正であることが入る
