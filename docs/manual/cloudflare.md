# 外部から使う（Cloudflare Tunnel）

[使い方の目次](README.md)

Cloudflare Tunnel（サーバから Cloudflare へつなぎ、ポートを開けずに外から使えるようにする仕組み）で、画面と API を外部から使う。

> **必須**: このサーバ自体に認証は無い。Cloudflare Access（公開用のホスト名の手前で利用者を確かめる仕組み）で、使う人を必ず制限する。制限しないと、URL を知った人は誰でも、ダウンロード、保存済みの cookie を使った取得、ログイン用ブラウザの操作ができる。

ログイン操作を外から行うと、入力した ID・パスワードと画面は Cloudflare を経由する。避けたい場合は、ログインだけ LAN の中で行う。

## 1. Access で使う人を制限する

行き先をつなぐ前に作る。先につなぐと、その間は誰でも開けるため。

1. Cloudflare の Zero Trust の画面で、`Access controls` → `Applications` → `Create new application` → `Self-hosted and private` を選ぶ。
2. `Add public hostname` で、使うホスト名（例: `dl.example.com`）を指定する。パスは空にして、ホスト名の全体を対象にする。
3. `Access policies` に、自分のメールアドレスだけを許可する（Allow）ポリシーを加える。
4. 作成後、アプリケーションの AUD tag（どのアプリケーションへの証明かを示す 64 文字の値）を控える。見つからなければ、次のコマンドの `kid=` の後ろの値がそれにあたる。

   ```sh
   curl -s -o /dev/null -w "%{redirect_url}\n" https://<ホスト名>/ | grep -o "kid=[0-9a-f]*"
   ```

## 2. Tunnel をつなぐ

1. Tunnel を作り、トークンを `.env`（compose ファイルと同じ場所。無ければ `.env.template` を写して作る）に書く。トークンは秘密なので、他人に見せない。

   ```sh
   CLOUDFLARE_TUNNEL_TOKEN=<トークン>
   ```

2. `Networking` → `Tunnels` → 対象の Tunnel → `Routes` で、1 で指定したホスト名の行き先を `http://web:80` にする。
3. 同じ画面の `Additional application settings` → `Access` で `Protect with Access`（Access で保護）を有効にし、チーム名（`<チーム名>.cloudflareaccess.com` の前の部分）と、1 で控えた AUD tag を入れる。Access を通っていない通信を、Tunnel の出口（cloudflared）でも拒否するようになり、1 の設定に漏れがあっても素通しにならない。
4. `.env` の `BROWSER_UI_URL` を `https://<ホスト名>` にすると、API が返す `login_url` も外から開ける。
5. 起動する。

   ```sh
   docker compose -f docker-compose.cloudflare.yml up -d --build --remove-orphans
   ```

`httpHostHeader`（行き先に渡すホスト名を書き換える設定）は使わない。ホスト名が変わると、画面からの操作が「別のサイトからの操作」として拒否される。

Cloudflare の画面の名前は変わることがある。設定ファイルで Tunnel を管理している場合、3 は `originRequest.access` の `required`・`teamName`・`audTag` にあたる。

## 3. 確かめる

- 普段の端末で `https://<ホスト名>/` を開き、Access の認証の後に画面が出る。
- 認証していないブラウザ（シークレットウィンドウなど）では、画面が出ない。次のコマンドも、`200` と設定の内容ではなく、認証画面への転送（`302`）か拒否（`403`）になる。

  ```sh
  curl -s -o /dev/null -w "%{http_code}\n" https://<ホスト名>/settings
  ```

## 通知を受け取る

この構成の `https://<ホスト名>/` は正規の証明書なので、そのまま[通知](webui.md#通知を受け取る)を使える。iPhone は、このページをホーム画面に追加してから、「通知」タブでオンにする（手順は `https://<ホスト名>/setup.html`）。

## API やショートカットから使う

iOS ショートカットや curl は、認証画面を操作できない。Access のサービストークン（機械用の鍵）を使う。

1. `Access controls` → `Service credentials` → `Service Tokens` → `Create Service Token` で作る。Client Secret は一度しか表示されない。
2. 1 で作ったアプリケーションに、操作（Action）が `Service Auth` のポリシーを加え、そのトークンを指定する。`Allow` では認証画面が出てしまう。
3. 要求に、次の 2 つのヘッダーを付ける。

   ```sh
   curl -X POST "https://<ホスト名>/download" \
     -H "CF-Access-Client-Id: <Client ID>" \
     -H "CF-Access-Client-Secret: <Client Secret>" \
     -H "Content-Type: application/json" \
     -d '{"url": "https://www.youtube.com/watch?v=XXXXXXXXXX", "async": true}'
   ```

Cloudflare は、応答が約 2 分無いと接続を切る。大きなプレイリストは、[`"async": true`](api.md#解析を待たずに受け付ける) を付けて送る（画面は常に付けている）。
