# Tasks

## 1. お試しページと組み立て

- [x] 1.1 `landing/demo/` に `server.js`（模擬サーバ）、`site.js`（架空のサイト）、`guide.js`（帯と案内）、`demo.css` を作り、手元で組み立てて開き、確認した画像と同じ画面になることを確かめる
- [x] 1.2 `.github/scripts/build-landing.py` を作る。`tests/test_landing.py` で、必要なファイルがそろうこと、`sw.js`・`manifest.json`・`setup.*` が無いこと、差し込む目印が無いと失敗すること、`INITIAL` が `site_settings.py` と一致することを確かめる
- [x] 1.3 `playwright.config.ts` のランディングページ用サーバを、組み立てた出力を配るように変え、今ある `landing.spec.ts` が通ることを確かめる
- [x] 1.4 `tests/e2e/landing-demo.spec.ts` を加え、specs の各場面と、外部への通信・模擬が知らない通信・画面のエラーが無いことを確かめる。ログインは、スマートフォンの日本語と英語、幅 320px、PC で通す

## 2. ランディングページのリンク

- [x] 2.1 `landing/index.html` の 2 つの節にリンクを出す。`landing.spec.ts` で、スマートフォンと PC、日本語と英語で 2 か所に出ることと、幅 360px で横にはみ出さないことを確かめる

## 3. 公開

- [x] 3.1 `ci.yml` の `pages` と `landing-preview.yml` で、組み立てた出力を配置する。組み立てたものを `/ytdlpServer/pr-preview/pr-0/` に当たる深さに置き、お試しページとの行き来ができることを確かめる
- [x] 3.2 `docs/landing.md` と `docs/development.md` に、お試しページの構成、手元での開き方、模擬に通信を足す方法を書き、書いたコマンドが動くことと `tests/test_docs.py` が通ることを確かめる

## 4. 全体の確認

- [x] 4.1 単体テストと E2E をすべて実行し、通ることを確かめる（手元では `web-app.spec.ts` の「左へ払うと消え…」だけが失敗した。変更前の `main` でも同じ環境で失敗し、CI では成功しているため、この変更によるものではない）

## Workflow follow-up

- [x] 利用者が iPhone の実機で確かめた（2027-01-02 に確認済みの連絡）。
- [x] archive し、`openspec/specs/landing-demo/` へ同期した。
