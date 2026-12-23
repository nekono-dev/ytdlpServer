# Proposal

## Why

`cookies.py`（343 行）は api・worker・browser に同一内容で 3 つ、`with_youtube_defaults` は api と worker に 2 つ、`presets.json` も 3 つある。「変更時は全部を揃えること」とコメントで求めているだけで、`cookies.py`・`presets.json` の同一性はテストで検査しているが、`with_youtube_defaults` は検査していない。食い違うと、ブラウザで保存した cookie を API・worker が別の規則で読む、解析時と実行時で YouTube の引数が変わる、といった不具合になる（`baseline-existing-specs` の design.md「観察した課題」2）。

## What Changes

- 複製をやめ、`common/` に置いた正本を、各アプリのイメージへビルド時にコピーする。**利用者から見える挙動は変えない**。
- 3 つのアプリが同じ cookie 処理の規則・プリセット・YouTube 既定を使うことを、仕様として固定する。

## Capabilities

### New Capabilities

<!-- なし -->

### Modified Capabilities

- `cookie-profiles`: 3 つのアプリが同一の規則に従うこと、YouTube 既定が解析時と実行時で同じであることを要件として追加する（ADDED）。

## Impact

- コード: `apiServer/src`・`workerServer/src`・`browserServer/src` の `cookies.py`・`presets.json`、`apiServer/src/function.py`・`workerServer/src/function.py` の `with_youtube_defaults`、各 `Dockerfile`、3 つの compose（browser のビルドコンテキストをリポジトリ直下にする）、`tests/`。
- 前提: `baseline-existing-specs` をアーカイブ済みであること。
