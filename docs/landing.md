# ランディングページ

ytdlp Server を紹介するページと、操作画面のお試しページ。`landing/` に置き、Cloudflare Workers で <https://ytdlpserver.nlabo.org/> に公開する。

| ファイル     | 内容                                             |
| ------------ | ------------------------------------------------ |
| `index.html` | 紹介するページのすべて（文章・見た目・言語の切り替え）   |
| `send.png`・`send_en.png` | 日本語と英語の操作画面の写真（390×780 の画面を 2 倍で撮影） |
| `icon.svg` | アプリのアイコン（見出しの横とfavicon。元の絵 `services/web/src/icons/icon.svg` の複写） |
| `og.png` | 共有時のリンクカードの絵（1200×630。日本語の写真とアプリのアイコンから作る） |
| `demo/` | お試しページのうち、操作画面に加えるもの（[説明](#お試しページ)） |

## 直す

公開するものを組み立て、<http://127.0.0.1:8000/> を開いて確かめる。お試しページは組み立てないと動かないため、`landing/index.html` を直接開いても進めない。直したら、組み立て直す。

```sh
python3 .github/scripts/build-landing.py build/landing
python3 -m http.server 8000 --bind 127.0.0.1 --directory build/landing
```

- 日本語と英語の文章は同じファイルにあり、`lang` 属性で表示を切り替える。片方を直したら、もう片方も直す。
- 最初はブラウザの言語に合わせ、選んだ言語をそのブラウザに記録する。
- 操作画面の見た目を変えたら、次のコマンドで 2 枚の写真とリンクカードの絵を撮り直す。写す内容と撮り方は `tests/landing-shots.mjs` にある。

  ```sh
  npm ci
  npm run landing:shots
  ```

  操作画面は端末のフォントで表示するため、そのまま撮ると、撮る環境のフォントになる。写真だけは、iPhone のフォントに近い Inter（英数字）と Noto Sans JP（日本語）に差し替えて撮る。どちらも SIL Open Font License で、`npm ci` で入る。

言語の切り替え、画面の幅、お試しページへのリンクは `tests/e2e/landing.spec.ts`、リンク先は `tests/test_docs.py` で確かめている。

## お試しページ

導入する前の人が、操作画面を模擬的に触れるページ（`demo/`）。ダウンロードの進み具合のほか、ログインが必要な見本では、架空のサイトへのログインから保存までを自分で操作できる。実際には何も保存せず、入力された内容も外へ送らない。

操作画面は `services/web/src` をそのまま使い、通信の相手だけを替える。そのため、操作画面を直せば、お試しページにも反映される。組み立て（`.github/scripts/build-landing.py`）が、操作画面のファイルと、サイトの定義（`services/common/` の `presets.json`・`site_modules.json`）を `demo/` に加える。通知の受け取りやホーム画面への追加に使うファイルは含めない。

| ファイル | 内容 |
| --- | --- |
| `server.js` | 模擬サーバ。操作画面の通信に、ページの中で答える。通知も、端末の許可を求めない偽物に替える |
| `site.js` | ログイン中の画面に映す架空のサイト（SAMPLE TV） |
| `guide.js` | 上の帯。お試しであることと、次に押すところを示す |
| `demo.css` | 帯の見た目 |

- 操作画面に新しい通信を足したら、`server.js` の `ROUTES` にも足す。足し忘れると、`tests/e2e/landing-demo.spec.ts` がその通信を見つけて失敗する（テストが通る操作の範囲に限る）。
- 操作画面の `index.html` を大きく変えると、差し込む場所が見つからず、組み立てが失敗する。`build-landing.py` の `EDITS` を合わせる。
- 架空のサイトは、実在のサイトに似せない。本物の ID やパスワードを入れないよう示す文と、ブラウザに資格情報の欄と思わせない処理（`guide.js` の最後）は外さない。

## 公開する

Cloudflare Workers の、静的ファイルだけを配信する機能で公開する。設定は `wrangler.jsonc`、配置の手順は `.github/scripts/deploy-landing.sh` にある。

本番への公開は、次のどちらかで行う。`main` に入っただけでは公開されない。どちらも、プレビューには影響しない。

### タグを付けたとき

`v` で始まるタグを付けると、[Release](development.md#release) が公開された後に、GitHub Actions（`.github/workflows/ci.yml` の `landing`）が、組み立てたものを本番へ配置する。
やり直すときは、GitHub の Actions の画面で、そのタグの実行の `landing` だけをやり直す。

### ページだけを手動で公開する

版を上げずにページだけを公開するときは、GitHub の Actions の画面で `landing-deploy` を選び、「Run workflow」を押す（Branch は `main` のまま）。コマンドでもよい。

```sh
gh workflow run landing-deploy.yml --ref main
```

`main` の内容を組み立てて本番へ配置する。Release は作らず、タグも動かさない。`main` 以外を選ぶと失敗し、公開しない。検査は動かさないので、`main` の `ci` が成功していることを先に確かめる。お試しページの操作画面も `main` のものになるため、まだ Release に無い変更が含まれることがある。

### プルリクエストのプレビュー

プルリクエストを作るか更新すると、GitHub Actions（`.github/workflows/landing-preview.yml`）が、そのプルリクエストのものを組み立てて Cloudflare のプレビューへ配置し、URL（`https://pr-<番号>-ytdlpserver-landing.nlabo.workers.dev/`）をプルリクエストのコメントに書く。プルリクエストを閉じると消える。プレビューを開くには、Cloudflare Access のログインが要る（`nlabo.workers.dev` はプレビュー専用で、許可した人だけが開ける）。本番の URL には制限をかけない。fork からのプルリクエストは、Cloudflare の鍵を渡せないため対象外。

共有時のリンクカード（`og:url`・`og:image`・`twitter:image`）は、`landing/index.html` には本番の絶対URLで書いてある。共有先のクローラは相対URLを解決しないことがあるためである。プレビューへ配置するときは、配置スクリプト（`.github/scripts/deploy-landing.sh`）がこの3つをプレビューのURLへ書き換える。そのまま置くと `og:image` が本番にまだ無い絵を指し、カードの絵が出ない。あわせて、絵のURLには内容ハッシュを版として付ける（`og.png?v=<ハッシュ>`）。共有先は同じURLのカードをキャッシュするため、絵を直しても旧いカードが出続けることがあるためである。メタタグの欠落や書き間違いがあると配置が失敗する。

### 最初の 1 回だけの設定

1. Cloudflare の管理画面で「Workers & Pages」を開き、`workers.dev` のサブドメインが決まっていなければ決める（プレビューの URL に使う）。
2. Cloudflare の API トークンを、テンプレート「Edit Cloudflare Workers」から作る。対象は、使うアカウントと `nlabo.org` だけに絞る。
3. GitHub のリポジトリの Settings → Secrets and variables → Actions に、次の 2 つを登録する。

   | 名前 | 値 |
   | --- | --- |
   | `CLOUDFLARE_API_TOKEN` | 2 で作ったトークン |
   | `CLOUDFLARE_ACCOUNT_ID` | Cloudflare のアカウント ID |

4. Cloudflare の Zero Trust の Access で、`nlabo.workers.dev` の URL を開ける人を制限する。公開前の内容を、ほかの人に見られないようにするため。

`ytdlpserver.nlabo.org` の DNS の記録と証明書は、最初に本番へ配置したときに Cloudflare が作る。手では作らない。

### 手元から配置する

ふだんは GitHub Actions が配置するので要らない。プレビューの不具合を調べるときなどに、手元から同じスクリプトを動かせる。

鍵は `.env.landing` に書く。サーバの設定の `.env` とは分ける（`.env` はサーバに置き、バックアップにも入るため）。Git には入らない。

```sh
cp .env.landing.template .env.landing
chmod 600 .env.landing
npm ci
.github/scripts/deploy-landing.sh preview <プルリクエストの番号>
```

### 前の公開先からの転送

前の公開先 <https://nekono-dev.github.io/ytdlpServer/>（移転前のリポジトリ `nekono-dev/ytdlpServer` の GitHub Pages）は、共有済みのリンクが切れないよう、今の URL へ移動させるページだけを残す。GitHub Pages は有効のままにし、`gh-pages` ブランチは消さない。

転送するページの元は `.github/gh-pages-redirect.html`。`gh-pages` へは一度置けばよく、自動では配置しない。同じ内容を `index.html`・`demo/index.html`・`404.html` の 3 か所に置く（`404.html` は、ほかの URL を開かれたときに使われる）。
