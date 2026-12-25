# ランディングページ

ytdlp Server を紹介する 1 ページ。`landing/` に置き、GitHub Pages で <https://nekono-dev.github.io/ytdlpServer/> に公開する。

| ファイル     | 内容                                             |
| ------------ | ------------------------------------------------ |
| `index.html` | ページのすべて（文章・見た目・言語の切り替え）   |
| `send.png`・`send_en.png` | 日本語と英語の操作画面の写真（390×780 の画面を 2 倍で撮影） |

## 直す

`landing/index.html` をブラウザで直接開いて確かめる。

- 日本語と英語の文章は同じファイルにあり、`lang` 属性で表示を切り替える。片方を直したら、もう片方も直す。
- 最初はブラウザの言語に合わせ、選んだ言語をそのブラウザに記録する。
- 操作画面の見た目を変えたら、次のコマンドで 2 枚の写真を撮り直す。写す内容と撮り方は `tests/landing-shots.mjs` にある。

  ```sh
  npm ci
  npm run landing:shots
  ```

  操作画面は端末のフォントで表示するため、そのまま撮ると、撮る環境のフォントになる。写真だけは、iPhone のフォントに近い Inter（英数字）と Noto Sans JP（日本語）に差し替えて撮る。どちらも SIL Open Font License で、`npm ci` で入る。

言語の切り替えと画面の幅は `tests/e2e/landing.spec.ts`、リンク先は `tests/test_docs.py` で確かめている。

## 公開する

`main` に入るたびに、GitHub Actions（`.github/workflows/pages.yml`）が公開する。手作業は要らない。
やり直すときは、GitHub の Actions の画面で `pages` を `main` に対して実行する。

リポジトリの Settings → Pages で、公開元（Source）を「GitHub Actions」にしておく必要がある（最初の 1 回だけ）。
