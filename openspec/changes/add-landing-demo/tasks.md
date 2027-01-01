# Tasks

## 1. お試しページと組み立て

- [ ] 1.1 `.github/scripts/build-landing.py` を作る。`tests/` の単体テストで、必要なファイルがそろい、`sw.js`・`manifest.json`・`setup.*` が無く、差し込む目印が無いと失敗することを確かめる
- [ ] 1.2 `ui/prototype/` を出発点に `landing/demo/demo.js`・`demo.css` を作る。単体テストで、`INITIAL` が `site_settings.py` と一致することを確かめる
- [ ] 1.3 `playwright.config.ts` のランディングページ用サーバを、組み立てた出力を配るように変え、今ある `landing.spec.ts` が通ることを確かめる
- [ ] 1.4 `tests/e2e/landing-demo.spec.ts` を加え、specs の各場面（送信から完了まで、設定、後で実行、削除、再実行、通知、ログイン、見本の URL、戻る、言語、読み込み直し）と、外部への通信・模擬が知らない通信・画面のエラーが無いことを、日本語と英語で確かめる

## 2. ランディングページのリンク

- [ ] 2.1 `landing/index.html` の最初の節と「入手する」の節に、スマートフォンのときだけリンクを出す。`landing.spec.ts` で、スマートフォンでは 2 か所に出ること、PC では出ないこと、幅 360px で横にはみ出さないことを、日本語と英語で確かめる
- [ ] 2.2 `ui/` の画像と同じ画面を撮り、並べて見比べ、違いが無いことを確かめる

## 3. 公開

- [ ] 3.1 `ci.yml` の `pages` と `landing-preview.yml` で、組み立てた出力を配置する。手元で組み立てたものを `/ytdlpServer/pr-preview/pr-0/` に当たる深さに置き、お試しページとの行き来ができることを確かめる
- [ ] 3.2 `docs/landing.md` に、お試しページの構成、手元での開き方、模擬に通信を足す方法を書き、書いたコマンドが動くことと `tests/test_docs.py` が通ることを確かめる

## 4. 全体の確認

- [ ] 4.1 単体テストと E2E をすべて実行し、通ることを確かめる

## Workflow follow-up

- プルリクエストのプレビューを、利用者が実機のスマートフォンで確かめる。
- 確認の後に archive し、`openspec/specs/landing-demo/` へ同期する。
