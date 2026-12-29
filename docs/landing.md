# ランディングページ

ytdlp Server を紹介する 1 ページ。`landing/` に置き、GitHub Pages で <https://nekono-dev.github.io/ytdlpServer/> に公開する。

| ファイル     | 内容                                             |
| ------------ | ------------------------------------------------ |
| `index.html` | ページのすべて（文章・見た目・言語の切り替え）   |
| `send.png`・`send_en.png` | 日本語と英語の操作画面の写真（390×780 の画面を 2 倍で撮影） |
| `icon.svg` | アプリのアイコン（見出しの横とfavicon。元の絵 `services/web/src/icons/icon.svg` の複写） |
| `og.png` | 共有時のリンクカードの絵（1200×630。日本語の写真とアプリのアイコンから作る） |

## 直す

`landing/index.html` をブラウザで直接開いて確かめる。

- 日本語と英語の文章は同じファイルにあり、`lang` 属性で表示を切り替える。片方を直したら、もう片方も直す。
- 最初はブラウザの言語に合わせ、選んだ言語をそのブラウザに記録する。
- 操作画面の見た目を変えたら、次のコマンドで 2 枚の写真とリンクカードの絵を撮り直す。写す内容と撮り方は `tests/landing-shots.mjs` にある。

  ```sh
  npm ci
  npm run landing:shots
  ```

  操作画面は端末のフォントで表示するため、そのまま撮ると、撮る環境のフォントになる。写真だけは、iPhone のフォントに近い Inter（英数字）と Noto Sans JP（日本語）に差し替えて撮る。どちらも SIL Open Font License で、`npm ci` で入る。

言語の切り替えと画面の幅は `tests/e2e/landing.spec.ts`、リンク先は `tests/test_docs.py` で確かめている。

## 公開する

GitHub Pages は `gh-pages` ブランチのルートを公開する。そのルートが本番で、`pr-preview/pr-<番号>/` の下がプルリクエストごとのプレビューになる。

`v` で始まるタグを付けたときだけ、[Release](development.md#release) が公開された後に、GitHub Actions（`.github/workflows/ci.yml` の `pages`）が `landing/` を `gh-pages` のルートへ配置する。`main` に入っただけでは公開されない。ルートへ配置するのはこのジョブだけで、プレビューは残る。
やり直すときは、GitHub の Actions の画面で、そのタグの実行の `pages` だけをやり直す。

プルリクエストを作るか更新すると、GitHub Actions（`.github/workflows/landing-preview.yml`）が、そのプルリクエストの `landing/` を `pr-preview/pr-<番号>/` へ配置し、URL（`https://nekono-dev.github.io/ytdlpServer/pr-preview/pr-<番号>/`）をプルリクエストのコメントに書く。プルリクエストを閉じると消える。fork からのプルリクエストは、書き込み権限が無いため対象外。

共有時のリンクカード（`og:url`・`og:image`・`twitter:image`）は、`landing/index.html` には本番の絶対URLで書いてある。共有先のクローラは相対URLを解決しないことがあるためである。プレビューへ配置するときは、配置スクリプト（`.github/scripts/publish-landing.sh`）がこの3つをプレビューのURLへ書き換える。そのまま置くと `og:image` が本番にまだ無い絵を指し、カードの絵が出ない。あわせて、絵のURLには内容ハッシュを版として付ける（`og.png?v=<ハッシュ>`）。共有先は同じURLのカードをキャッシュするため、絵を直しても旧いカードが出続けることがあるためである。メタタグの欠落や書き間違いがあると配置が失敗する。

リポジトリの Settings で、次の 2 つを設定しておく必要がある（最初の 1 回だけ）。

- Pages: 公開元（Source）を「ブランチ」にし、`gh-pages` のルート（`/`）を選ぶ。
- Environments → `github-pages`: 公開を許すもの（Deployment branches and tags）に `v*` タグと `gh-pages` ブランチを加える。無いと、`pages` が拒否されて失敗する。
