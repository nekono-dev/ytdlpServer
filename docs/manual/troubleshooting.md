# 困ったとき

[使い方の目次](README.md)

## 画面が開かない

コンテナの状態と、入口（`web`）の記録を見る。

```sh
docker compose -f <ファイル> ps
docker compose -f <ファイル> logs --tail 50 web api
```

- `web` が `Up` でない: 起動し直す（`docker compose -f <ファイル> up -d --build`）。ポートが重なっている場合は[次の項目](#port-is-already-allocated-と出て起動しない)。
- すべて `Up` なのに開かない: サーバの中で `curl -I http://localhost:8080/` を試す。`200` が返るなら、IP アドレスの間違いか、サーバのファイアウォールが 8080 番を止めている。
- 画面は出るが「サーバにつながりません」や「エラー (502)」と出る: `api` の記録に理由が出ている。起動の直後なら、少し待って読み込み直す。

## Cloudflare Tunnel で、認証の後に「Bad gateway」（502）と出る

Tunnel の行き先が、今は無いコンテナを指していることが多い。Cloudflare の画面で、行き先を `http://web:80` にする（[Tunnel をつなぐ](cloudflare.md#2-tunnel-をつなぐ)）。

## `port is already allocated` と出て起動しない

同じ番号のポートを、ほかのソフトウェアが使っている。

- 443 番: 以前の版の `nginx` のコンテナが残っていることがある。`--remove-orphans` を付けて起動する。
- それ以外: compose ファイルの `ports` の左側の番号を、空いているものに変える（例: `8080:80` を `8081:80`）。画面のポートを変えたら、`.env` の `BROWSER_UI_URL` も合わせる。

## 画面の操作で「別のサイトからの操作は受け付けません。」と出る（403）

画面を開いた URL と、サーバに届いたホスト名が違っている。間に入るもの（Cloudflare Tunnel や、別に用意したリバースプロキシ）が、ホスト名を書き換えていると起きる。

- Cloudflare Tunnel: `httpHostHeader` の設定を消す（[Tunnel をつなぐ](cloudflare.md#2-tunnel-をつなぐ)）。
- リバースプロキシ: 元の `Host` ヘッダーを、ポート番号も含めてそのまま渡す（nginx なら `proxy_set_header Host $http_host;`）。

## `login_required`（HTTP 401）が返る

サイトの cookie が未保存、または期限が切れている。[ログインが必要な場合の応答](api.md#ログインが必要な場合の応答401)の `login_url` を開き、ログインして保存し直す。

## X のログインで `We've temporarily limited your login. Please try again later.` と表示され、パスワード欄が出ない

X 側が、このサーバのブラウザからのログインを制限している。ログイン画面で、実在するユーザ名を送ったときだけ出る（存在しないユーザ名では出ない）。

原因は、**ブラウザのタイムゾーンが、サーバの外向き IP の所在地と食い違っていること**（UTC のまま、IP は日本、など）。次のように `TZ` を IP の所在地に合わせて、`browser` を作り直す。

```sh
# .env（compose ファイルと同じ場所）
TZ=Asia/Tokyo
BROWSER_LANG=ja,en-US,en
```

```sh
docker compose up -d --build browser
```

- 既定は `Asia/Tokyo`（日本語）。海外のサーバや VPN 経由で出ている場合は、その所在地のタイムゾーン（例: `America/New_York`）と言語（例: `en-US,en`）にする。
- `TZ` が UTC のままだと、`browser` のログに `WARNING: TZ is UTC` が出る。
- 制限された直後は、設定を直しても、しばらく同じ表示になることがある。試行を繰り返さず、時間をあけて試す。

## `yt-dlp probe failed; requested a yt-dlp update check.` が返る

yt-dlp が対応していない URL・動画である可能性がある。しばらく待って、もう一度リクエストする（dispatcher が新版の確認を行う。新版があれば自動で切り替わる）。繰り返す場合は URL と `options` を確認する。

## `保存先のフォルダを使えません` になる

保存先のドライブや共有フォルダ（NAS など）につながっているか、書き込めるかを確かめる。直した後、状況の画面で「再試行」を押す。詳しい理由は worker のログに `destination unavailable` として出る。

## `この動画はご覧いただけません` になる（YouTube）

もう一度リクエストする（yt-dlp の新版が自動で使われる）。改善しない場合は pot-provider を再起動する。

```sh
docker compose -f <ファイル> restart pot-provider
```

## `client and server have different API versions`

`/etc/docker/daemon.json` に追記して、Docker を再起動する。

```diff
  {
    ...
+   "min-api-version": "1.32"
    ...
  }
```
