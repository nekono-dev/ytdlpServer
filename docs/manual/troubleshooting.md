# 困ったとき

[使い方の目次](README.md)

Windows 版だけのことは、[Windows 版で困ったとき](#windows-版で困ったとき)にまとめてある。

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

## Bilibili で `HTTP Error 412` や `extracted extension ('html') is unusual` になる

Bilibili は、接続元が名乗るソフトの名前（User-Agent）によって動画を断ることがある。また、yt-dlp は、画面の言語が入った URL（`/ja/video/…` など）を動画と見分けられない。標準の[モジュール](webui.md#サイトごとの処理モジュールを変える)が両方に対処するので、まず次を確かめる。

- 画面の「サイト」→「Bilibili」の「モジュール（JSON）」が標準のままか。変えていたら「標準のモジュールに戻す」を押して保存する。
- API で `module` を指定していないか。指定すると標準のものは使われない。
- `options` に `User-Agent` を書いていないか。書くと、そちらが使われる。

それでも 412 になるときは、Bilibili の判定が変わった可能性がある。モジュールの `User-Agent:yt-dlp` を別の名前に変えて試す。

## `wrong --add-headers formatting` になる

オプションの値を引用符で囲んでいる。`--add-headers User-Agent:yt-dlp` のように、囲まずに書く（[書き方の決まり](download.md#書き方の決まり)）。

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

## Windows 版で困ったとき

まず、通知領域のアイコンのメニューから「ログを開く」を選び、`ytdlp-server.log` の終わりのほうを見る。

- **アイコンに赤い印が付く**: 足りないものか、設定の誤りがある。マウスを乗せると理由が出る。メニューの「設定」で直す。
- **「ほかのアプリが使っているため開けません」**: 設定画面の「詳細設定」で、ポート番号を別の番号（例: `8081`）に変える。
- **PC では開けるが、スマートフォンでは開けない**: [ファイアウォールの許可](windows.md#4-ファイアウォールで許可する)と、同じ LAN（Wi-Fi）につながっていることを確かめる。来客用の Wi-Fi は、ほかの端末につなげないことが多い。
- **「このホスト名では開けません」（403）**: PC の IP アドレスで開く。独自の名前で開くなら、設定画面の「この PC の別名」に書く。
- **「yt-dlp が見つかりません」**: `yt-dlp.exe` を移したか、ウイルス対策ソフトが隔離した。戻すか、`ytdlp-server.exe` と同じフォルダに置いて「再起動」を選ぶ。設定画面の「winget でインストール」で入れてもよい。
- **「保存先のフォルダを使えません」**: 保存先のドライブや NAS につながっているか、エクスプローラーで開いて確かめる。つながったら、画面で再試行する。
- **YouTube だけ失敗する（`Requested format is not available` など）**: ログに `deno was not found` があれば、`deno.exe` を `ytdlp-server.exe` と同じフォルダに入れて「再起動」を選ぶ。あるのに失敗するなら、yt-dlp を新しくする。それでも駄目な動画は、[Docker 版との違い](windows.md#docker-版との違い)のとおり取得できないことがある。
- **winget でのインストール・変更・更新・アンインストールに失敗する**: 設定画面の下に出る文が理由。通信の失敗なら、時間をおいて押し直す。「自分で消してください」と出たら、示された古いファイルを自分で消す。消すまでは、古いほうが使われることがある。続けて失敗するなら、PowerShell で `winget install --id yt-dlp.yt-dlp --exact` を実行し、出る文を確かめる。
- **winget のボタンが出ない**: winget が無い。Microsoft Store で「アプリ インストーラー」を入れるか更新し、設定画面を開き直す。winget を使わずに[自分で置く](windows.md#winget-を使わない場合)こともできる。
- **設定画面の QR コードを読み取っても開けない**: スマートフォンが同じ LAN（Wi-Fi）につながっているか、[ファイアウォール](windows.md#4-ファイアウォールで許可する)で許可したかを確かめる。PC が複数のネットワークにつながっていると、別のほうのアドレスが出ることがある。
- **「ブラウザが見つかりません」**: Chrome か Edge を入れるか、設定画面の「詳細設定」で場所を選ぶ。
- **画面からログインできない**: [cookie のファイルを置く](windows.md#サイトへのログイン)。
