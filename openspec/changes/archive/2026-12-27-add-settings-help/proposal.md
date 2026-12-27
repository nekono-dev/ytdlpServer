# Proposal

## Why

サイトの設定には「オプションを直接書く」「ファイル名」のように、書き方を知らないと埋められない欄がある。いまは説明書を別に開かないと、何を書けるのかが分からない。

## What Changes

- 設定の欄ごとに、見出しの横へ「?」のボタンを置く。押すと、その欄の短い説明が、小さな枠で浮いて出る。
- 枠は開いたまま使える。設定の欄に重ならず、入力・切り替え・スクロールを続けられる。
- 「オプションを直接書く」と「ファイル名」の枠には、したいことと入る内容を並べた表を出す。行を押すと欄に入り、もう一度押すと外れる。区切りの空白は自動で入る。
- 表に載せるオプションは、このサーバで使えるものだけにする。
- 同じ欄を使う「今回だけ変える」にも、同じ「?」が出る。説明は日本語と英語で用意する。
- オプションの規定値に `--merge-output-format mp4` を加え、「mp4 にまとめる」の切り替えを外す。保存済みの設定は書き換えない。

## Capabilities

### New Capabilities

- `settings-help`: 設定の欄の意味と代表的な値を、画面の中で確かめ、押して入れられること
- `default-options`: 画面から送るときに使う、オプションの規定値

### Modified Capabilities

なし

## Impact

- 画面: `services/web/src/` の `app.js`・`style.css`・`en.js`・`index.html`。Docker 版と Windows 版は同じ画面を使うため、両方に出る。
- 規定値: `services/api/src/site_settings.py` と、同じ内容を持つ `services/windows/src/login_check.py`
- 文書: `docs/manual/webui.md`・`webui_en.md`
- テスト: `tests/e2e/`、`tests/test_i18n.py`、`tests/test_api_web.py`
- API と設定ファイルの形は変わらない。API を直接呼んだときの動きも変わらない。
