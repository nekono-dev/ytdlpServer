# Design

## Context

動機は proposal.md を参照。設計に関わる現状は次のとおり。

- cookie 保存用の画面は `services/browser/src/index.html` の 1 ファイルで、browser が 8080 番で直接配信している。認証も、接続元の確認も無い。
- api は解析（yt-dlp の実行）が終わるまで応答しない。Cloudflare は 125 秒で打ち切る。
- ジョブの記録は Redis にあるが、読み出す API が無い。Redis は保存先を指定しておらず、作り直すと消えることがある。
- 画面の見た目と操作は、動く試作で決めた。

## Goals / Non-Goals

**Goals:**

- 試作で決めた画面を、そのまま製品の画面にする
- 今の API の呼び出し方と、公開しているポートを変えない

**Non-Goals:**

- アプリ自身による利用者の認証（外は Cloudflare Access、LAN は今までどおり信頼する）
- ダウンロードの進み具合（%）の表示、実行中のものの中止、「後で実行」の 1 件ずつの削除（今の API に無い）
- 手元の端末への動画の保存

## Decisions

### 1. 画面の見た目と操作は、文章ではなく `services/web/src` を正本とする

試作を文章に直してから作り直すと、細部が失われる。試作の HTML・CSS・JavaScript を土台に、この変更の中で先に実装した。仕様書には、守るべき動作だけを書く。

### 2. 素の HTML と JavaScript のままにする

React などの部品と、組み立ての工程は入れない。画面は 3 つと編集・ログインだけで、今の画面のコードも引き継げる。JavaScript は役割ごとに分ける。

| ファイル | 役割 |
| --- | --- |
| `app.js` | 3 つのタブ、サイトの編集、下から開く欄 |
| `login.js` | ログイン中の画面。今の画面の処理を移したもの |
| `gesture.js` | スワイプと、ブラウザの戻る操作 |
| `api.js` | サーバの呼び出し |
| `i18n.js`・`en.js` | 言語の切り替えと英語の対訳 |

`light-dark()` は古い端末で色が抜けるため使わず、`prefers-color-scheme` で切り替える。基調色は yt-dlp のロゴに合わせた落ち着いた赤とし、主なボタンと操作の文字に使う。失敗と削除は、赤と見分けられるように黄土色とし、「実行中」は文字色とする。画面の文はコードに日本語で書き、英語は対訳表（`en.js`）から引く。最初の言語は `navigator.languages`（ブラウザが `Accept-Language` で送るものと同じ順）で決める。画面のファイルは固定の内容で配信しており、サーバ側で要求のヘッダーを見て作り分けるより単純なため。ログイン中は、ほかの入力欄を画面から取り除く。パスワードマネージャが欄を見分けられなくなるため。

### 3. 入口は nginx の `web` コンテナに置く

`services/nginx` を `services/web` に置き換え、3 つの構成すべてで使う。

| パス | 行き先 |
| --- | --- |
| `/`、`/app.js` など | 画面のファイル |
| `/download`、`/schedule`、`/auth`、`/jobs`、`/settings` | api（パスはそのまま） |
| `/login/` | browser（`/login` を除いて渡す。`/login/ws` は WebSocket） |

API のパスを変えないので、443 番や Tunnel のホスト名で今 API を使っている人の呼び出しも変わらない。

- 代案: browser に画面と中継を持たせる → 外から届く役割と Chromium が同じコンテナに入るため採らない
- 代案: api に画面と中継を持たせる → 今の Flask と waitress は WebSocket を扱えないため採らない

### 4. ポートと URL は今のものを引き継ぐ

`web` が 8080 番を受け、browser はポートを公開しない。`BROWSER_UI_URL` と、`/?profile=…&start_url=…` の形の `login_url` はそのまま使える。5000 番も残す。Tunnel の行き先は `http://web:80` に変える。

### 5. サイトの設定はファイルに置き、api が持つ

`settings/sites.json` に保存し、api だけに書き込みを許す。Redis は消えることがあり、`cookies/` は秘密の置き場なので混ぜない。書き込みは、今の cookie と同じく一時ファイルからの置き換えで行う。

| API | 内容 |
| --- | --- |
| `GET /settings` | `default` と `sites`（`name`・`label`・`domains`・`options`・`savedir`・`namefield`・`preset`・`login`・`updated_at`・`start_url`） |
| `PUT /settings/default` | 既定の設定の保存 |
| `PUT /settings/sites/<名前>` | サイトの設定の保存。無ければ追加 |
| `DELETE /settings/sites/<名前>` | 設定の削除。最初からあるサイトは 400 |

- 名前は cookie のプロファイル名と同じ規則にし、同じ名前なら同じサイトとして 1 件にまとめる。`login` は `valid`・`expired`・`missing`。
- `domains` は設定を選ぶためだけに使う。cookie を保存するドメインは今までどおりプロファイル側が決める。
- 設定のために追加したサイトには、ログインを始める URL が無い（`start_url` が `null`）。最初のログインのときに画面で尋ねる。
- サイトを消すときは、画面が browser のプロファイルと api の設定を順に消す。ログイン操作中なら browser が 409 を返し、設定も残す。

### 6. 設定の適用は画面で行う

画面が URL に合う設定を選び、`options`・`savedir`・`namefield` として `/download` に入れる。送る前に内容を見せられ、「今回だけ」の変更も同じ形で送れる。API を直接呼ぶ人の結果は変わらない。

### 7. 解析は、受け付けの記録を作ってから裏で行う

`"async": true` のとき、`ytdlp:intakes:<id>` に内容と状態（`probing`・`failed`）を書いて 202 と `id` を返す。api の中の少数のスレッドが順に解析し、成功したら記録を消してジョブを積む。失敗したら理由を記録する。

- 積む処理と記録の削除は、1 回の Redis の操作（MULTI）にまとめる。二重に積まないため。
- api が起動したとき、`probing` のまま残った記録は「中断」の失敗にする。
- 記録は、ジョブと同じく 7 日で消す。
- `/download/scheduled` は、予約を 1 件ずつ受け付けの記録へ移す。1 件のログイン待ちで、残りが止まらない。

### 8. 状況の一覧は `GET /jobs` で返す

`{"jobs": [...], "counts": {...}}` を返す。1 件は `id`・`status`（`probing`・`queued`・`in_progress`・`failed`・`completed`）・`title`・`url`・`savedir`・`created_at`・`finished_at`・`failed_count`・`error`・`error_code`・`auth_profile`・`thumbnail`。

`thumbnail` は、api が小さくしてコンテナの中に置いた画像のパス。一覧に出たときに裏で取得し、Redis の記録が消えたら消す。画面から動画サイトの画像を直接読むと、期限切れや外部からの表示の拒否で出ないことがあるため採らない。

失敗の記録のうち、失敗回数が 0 でログイン待ちでないもの（再試行を指示した直後や、停止で中断したもの）は、すぐに再び実行されるため `queued` として返す。

画面は、表示されている間だけ 3 秒ごとに読む。サーバから送る方式（SSE など）は、Tunnel の途中で切れたときの扱いが増えるため採らない。オプションの値はパスワードを含みうるため返さない。`error` は、yt-dlp の出力のうち `ERROR:` の行だけを、長さを限って返す。

### 9. 別のサイトからの操作は、`web` で `Origin` を見て拒否する

`Origin`（要求を起こしたページの場所）が付いていて、`Host` と違う要求は 403 にする。対象は GET・HEAD 以外と、`/login/ws`。`Origin` の無い curl やショートカットは通す。埋め込みは `frame-ancestors 'none'` で拒む。

### 10. Access の確認は cloudflared に任せる

Tunnel の設定で「Access の証明を必須にする」（`originRequest.access`）を有効にし、cloudflared が確かめる。アプリに署名の検査を書かずに済み、Access の設定漏れで素通しになることを防げる。

## Risks / Trade-offs

- [ログインの ID・パスワード・画面が Cloudflare を経由する] → 利用者が了承済み。手順書に明記する
- [LAN の中には認証が無い] → 今と同じ前提。手順書に残す
- [iOS ショートカットなどで、外から API を直接使えなくなる] → Access のサービストークン（機械用の鍵）の付け方を手順書に書く
- [api の再起動で、解析の途中のものが失敗になる] → 画面から再試行できる
- [iPhone の Safari は、画面の左端からの右スワイプで前のページへ戻る] → 欄と編集の画面を履歴に積み、どちらの操作でも同じ動きにする。ホーム画面から開いたときは戻るボタンが無く、iOS の「戻る」が画面のスワイプと同時に動いてしまうため、履歴を積まない
- [実機でのスワイプとパスワードマネージャは、自動テストで確かめきれない] → 利用者が普段の端末で確かめる作業を tasks.md に入れる

## Migration Plan

1. `web` を足した構成に入れ替えて起動し直す（`up -d --build --remove-orphans`）。8080 番の持ち主が browser から `web` に変わる。
2. Tunnel を使っている場合は、Access の設定を済ませてから、行き先を `http://web:80` に変える。
3. 戻すときは、前の版の compose で起動し直す。`settings/` は前の版では使われないだけで、害は無い。
