# Spec Delta

## ADDED Requirements

### Requirement: 保存先は DOWNLOAD_DIR の配下に限る
worker は、`DOWNLOAD_DIR/<savedir>` の `.`・`..` を解消した結果が、`DOWNLOAD_DIR` 自身でもその配下でもない場合、ディレクトリを作成せず yt-dlp も実行せず、ジョブを失敗として記録しなければならない（SHALL）。

#### Scenario: キューに残っていた不正なジョブ
- **WHEN** `savedir` が `..` のジョブをキューから取り出す
- **THEN** ディレクトリは作られず、ジョブは `failed` になり、失敗の内容に保存先が不正であることが入る

#### Scenario: 配下のシンボリックリンク
- **WHEN** `savedir` が、`DOWNLOAD_DIR` の直下に運用者が置いたシンボリックリンクの名前
- **THEN** 従来どおり、リンク先へ保存される
