# Design

## Context

- worker は yt-dlp を `--no-progress` で起動し、終わるまで `communicate()` で待つ（`download.py`）。進み具合はどこにも記録していない。
- ジョブの名前は最初の実行で予約して `output_name` に記録し、以後の再実行でも使う（`jobs.reserve_output_name`）。
- `POST /download/retry` は失敗の記録の `failed_count` を 0 に戻すだけで、完了の記録は対象外。
- 右スワイプは、今は左隣のタブへの移動に使っている（`app.js` の `swipe` の候補）。
- 通知（Web Push）を iPhone で受けるには、iOS 16.4 以降で、端末が信頼する証明書の HTTPS で開き、ホーム画面に追加する必要がある。
- Docker 版の `docker-compose.nginx.yml` は、起動のたびに自己署名の証明書を作り直す。iPhone には信頼されない。Windows 版は HTTP と LAN だけ。
- 確かめたこと（yt-dlp 2025.12.08 と手元の ffmpeg）:
  - `--progress-template` で、取得の量・速さ・残り時間と、後処理（`Merger` など）の開始と終了を 1 行ずつ出せる。
  - 合成の割合は yt-dlp からは出ない。`--ppa "Merger+ffmpeg_o:-progress <ファイル>"` を渡すと、ffmpeg が処理済みの時間を書き出す。
  - 動いたコマンドの指定（このまま使える。値が無い項目は `NA` になる）:

    ```text
    --newline --progress
    --progress-template "download:DL %(progress.status)s %(progress.downloaded_bytes)s %(progress.total_bytes)s %(progress.total_bytes_estimate)s %(progress.speed)s %(progress.eta)s %(info.format_id)s %(info.vcodec)s %(info.duration)s"
    --progress-template "postprocess:PP %(progress.status)s %(progress.postprocessor)s"
    --ppa "Merger+ffmpeg_o:-progress <ファイル> -stats_period 0.5"
    ```

    出力は `DL downloading 1477319 1477319 NA 19912413.7 0 v h264 60`（後ろの 2 つは、映像の形式と動画の長さ。音声だけの取得では、形式が `none`）、`PP started Merger`、`PP finished Merger` の形。ffmpeg のファイルには `out_time_us=57300000`、終わると `progress=end` が追記される。
  - yt-dlp の上書き指定（`--force-overwrites`）は、取得する前に既存のファイルを削除する。

## Goals / Non-Goals

**Goals:** Docker 版と Windows 版で同じ動きにする。進み具合の記録と通知で、ダウンロードが遅くなったり失敗したりしない。

**Non-Goals:** 実行中の中止。合成以外の後処理（音声への変換、サムネイルの埋め込みなど）の割合。ログイン待ちの失敗の再実行。失敗した通常のダウンロードの再試行の動きの変更（途中のファイルから続ける）。Docker 版での証明書の発行。Windows 版を LAN の外から使えるようにすること。オフラインでの画面の表示。

## Decisions

### 完了の再実行は、記録をキューへ積み直す
API が完了の記録を読み、同じ id の新しいジョブ（`overwrite` の印と `output_name` 付き、`created_at` は今）をキューへ積んで、完了の記録を消す。`options` と `module` は、記録では JSON の文字列なので、元の形に戻してから積む。1 つの pipeline で行い、記録の削除（`job_status.remove`）と同じ lock で守る。worker は `overwrite` と `output_name` を実行中の記録へ引き継ぐ。
- 完了を失敗の記録へ移して再試行に乗せる案は、失敗していないものが一覧や件数に失敗として現れうるので採らない。
- 再実行した記録は、新しい順の一覧の上に来る。

### 上書きは、一時フォルダに取得してから移す
`overwrite` のジョブは、保存先の中の `.rerun-<id から作る 8 文字>` に取得し、成功したら中のファイルを 1 つずつ `os.replace` で保存先へ移す。実行の前と後（成功・失敗・中断のすべて）でこのフォルダを消す。
- `--force-overwrites` は、失敗すると前のファイルが残らないので使わない。
- 同じフォルダの中に置くので、移動は名前の付け替えで済む。
- 失敗した再実行は、次回は最初から取り直す（途中のファイルは残さない）。
- 保存先の名前の予約の確認（`名前.*`）には、一時フォルダは当たらない。

### 進み具合は、yt-dlp の出力を 1 行ずつ読んで記録する
`--newline --progress --progress-template` で、他の出力と区別できる印を付けた行を出させる。標準出力と標準エラー出力は別々のスレッドで読み続け（詰まりを防ぐ）、進み具合の行は完了の記録の `output` に残さない。
実行中の記録の `progress` 項目へ、下の「API の形」の JSON を、最大で 1 秒に 1 回書く。書き込みの失敗は警告にとどめる。実行の終了時は書き込みを止めてから状態を変え、`progress` を空にする。

### 合成の割合は、ffmpeg の書き出す時間 ÷ 動画の長さ
`Merger` の開始の行を受けたら、ジョブごとの一時ファイルを 1 秒ごとに読み、`out_time_us` を動画の長さ（進み具合の行に含める）で割る。上限は 99%。`progress=end` の後と、ほかの後処理の間は「仕上げ中」にする。
- 出力ファイルの大きさを入力の合計と比べる案は、途中のファイル名を推測する必要があり、ずれやすいので採らない。
- ffmpeg の引数に渡すパスは、Windows の `\` と空白が壊れないように `/` 区切りにして引用する。

### 見た目は、画像と値を基準にする
[ui/README.md](ui/README.md) に、確認済みの画像、元の HTML、寸法・色・文、照合のしかたを置く。文章だけでは細部が落ちるため、画面を作る作業は、基準と並べた画像で利用者の了承を得るまで完了にしない。

### 画面
- 行の候補に「右」を足し、タブの移動より先に選ぶ。左右で後ろの色と文字を分ける。
- 完了の行には再実行のボタンを置く（指の端末では `.erase` と同じく見せない）。失敗の行は今の「再試行」ボタンを使う。
- 確認は、下から開く欄ではなく中央のダイアログにする。戻る操作は今の `gesture.js` の `open` / `cancel` に乗せる。
- 進み具合のバーは行の下端に幅いっぱいで置く。3 秒ごとの描き直しは今の仕組みのまま使う。

### 番号の形
`reserve_output_name` の ` (n)` を `_{n:03d}` に変えるだけにする。

### 通知は api がまとめて送る
worker と api は、知らせる出来事を保存先の列（`ytdlp:push:events`）へ積むだけにし、api の 1 つのスレッドが取り出して送る。暗号の部品は api だけに入れればよく、送信の遅れや失敗が worker に及ばない。Windows 版は同じプロセスの中で同じスレッドを動かす。
- 積むのは、完了、再試行を使い切った失敗、ログイン待ち、解析の失敗のとき。異常終了の回収で再試行を使い切った場合も含める。
- 登録した端末は、宛先ごとのキー（`ytdlp:push:subs:<ハッシュ>`、期限なし）に置く。配信先が 404 か 410 を返したら消す。
- 送信元を示す鍵は、初回に作って `settings/` に置く。作り直すと、全端末で登録し直しになる。
- 宛先は、Apple・Google・Mozilla・Microsoft の配信先のホストの https だけにする。登録の宛先にサーバから通信するため、LAN の中への踏み台にされないようにする。
- 文は、登録したときの画面の言語で作る（英語は「Download complete」「Download failed」「Login required」）。
- 送れないものは 1 日で捨てる。登録した端末が無ければ、送らずにすぐ捨てる（履歴には残る）。
- 端末が選んだ種類（`completed`・`failed`）は、登録と一緒にサーバに置き、送るときに見る。`login` は `failed` に含める。画面の切り替えの状態は、端末の `localStorage` に持ち、変えるたびに登録し直す。
- 送信は `cryptography` で直接組み立て、規格 (RFC 8291) の例の値でテストする。`pywebpush` は間接の部品が多く、Windows 版のライセンス文の対象が増えるので採らない。

### 通知の履歴は、状況の記録とは別に持つ
出来事を列へ積むときに、保存先の別のキー `ytdlp:push:history`（新しいものを末尾に足す一覧）にも足し、30 日より古いものを先頭から捨てる。送信とは独立なので、登録した端末が無くても残る。状況の記録を消しても、履歴は変わらない。
- 完了の記録から作る案は、記録を消すと履歴も消え、ログイン待ちや解析の失敗の扱いも分かれるので採らない。

### 通知タブを出す条件
画面が、SSL のページ（`isSecureContext`）で `serviceWorker`・`PushManager`・`Notification` があり、iPhone ではホーム画面から開いているときだけ出す。条件を満たさないときは、下のタブは今の 3 つのままにし、「状況」の一番下に手順への案内を置く。

### 通知を受けるスクリプトは、通知だけを扱う
`sw.js` は、届いた通知の表示と、押されたときに「状況」を開くことだけを行う。画面のファイルは保存しない（更新した画面がすぐ使われる今の動きを保つ）。

### Windows 版の SSL は、別のポートで足す
`config.toml` に `ssl`（規定は `false`）と `ssl_port`（規定は `8443`）を足す。HTTP のポートは残し、証明書を入れる前の `setup.html` の表示に使う。LAN の外と別のサイトを断る今の確認は、両方のポートに同じものを使う。
- 初回かどうかは、設定ファイルのひな形を作ったか（`create_template` の戻り値）で決める。ダイアログ、足りないソフトウェアの設定画面、の順に出す。
- yt-dlp が無いと `app_config.load` が誤りになり、サーバが動かない。その間は `setup.html` を開けないため、証明書の画面は、SSL が有効でサーバが動き始めたときに、まだ出していなければ出す（出したかは、データの置き場のファイルで覚える）。
- ダイアログと証明書の画面は、今の設定画面と同じく別のプロセス（`--welcome`・`--certificate`）にする。画面の部品 (Tk) を、通知領域のものと混ぜないため。
- 設定画面とメニューに出すアドレスは、SSL が有効なら https の方にする。

### 証明書は、PC ごとの発行元とサーバの証明書の 2 段にする
発行元（10 年）を iPhone に入れ、サーバの証明書（397 日）はアプリが作り直す。サーバの証明書を直接信頼させると、期限やアドレスの変更のたびに iPhone で入れ直しになる。
- 発行元には、使える名前の制限（LAN 用の IPv4、PC の名前、`<PC の名前>.local`）を付ける。`allowed_hosts` の名前は対象にしない。
- 鍵は `%LOCALAPPDATA%\ytdlpServer\certs\` に置き、配布するのは発行元の証明書だけにする。

### `setup.html` の値は、サーバから読む
ページは `GET /setup/info` で、版の種類、SSL の状態、PC の値（IP アドレス、サブネット マスク、ゲートウェイ、DNS、自動か手動か）を読んで表示する。
- URL に値を付ける案は、QR コードを通さずに開くと値が出ず、偽の DNS などを付けたリンクを作れてしまうので採らない。
- Docker 版は種類だけを返し、サーバの中のアドレスは返さない。

### API の形
| 入口 | 内容 |
| --- | --- |
| `GET /jobs` | 各記録に `progress` を足す。実行中は `{"stage": "video", "percent": 62.1, "downloaded": 1477319, "speed": 8400000, "eta": 24}`、ほかは `null`。`stage` は `video`・`audio`・`download`・`merge`・`finish`。分からない値は `null` |
| `POST /download/retry` | `ids` に完了の id も書ける。応答の形は変えない |
| `GET /push/key` | `{"key": "<base64url>"}`。端末の登録に使う、送信元の公開鍵 |
| `POST /push/subscriptions` | `{"endpoint": "...", "keys": {"p256dh": "...", "auth": "..."}, "lang": "ja", "completed": true, "failed": true}`。201。同じ宛先なら上書き。`completed`・`failed` を省くと `true` |
| `DELETE /push/subscriptions` | `{"endpoint": "..."}`。200。無くても 200 |
| `GET /push/history` | `{"items": [{"kind": "completed", "title": "...", "at": 1798300000}]}`。新しい順。`kind` は `completed`・`failed`・`login`。`title` は題名（無ければ URL） |
| `GET /setup/info` | Docker 版は `{"platform": "docker"}`。Windows 版は `{"platform": "windows", "ssl": true, "ssl_url": "https://192.168.1.23:8443/", "name": "DESKTOP-01", "network": {"address": "...", "mask": "...", "prefix": 24, "gateway": "...", "dns": "...", "dhcp": true}}`。取得できない値は `null` |
| `GET /setup/ca.crt` | 発行元の証明書。種類は `application/x-x509-ca-cert`。Docker 版と、SSL が無効のときは 404 |

nginx の `location` の並びと `gateway.py` の `API_PATHS` に、`push` と `setup` を足す（`/setup.html` と `/sw.js` は、画面のファイルとして今のまま配られる）。

### 手順のページは日本語だけにする
Windows の設定画面の画像が日本語なので、`setup.html` は日本語だけで作る。操作画面に足す文は、今までどおり英語の対訳も作る。

### 画像
通知の絵は、アプリに入れる PNG にする。iPhone の手順は、画面を簡単にした自作の絵にする。文言は、公開後に利用者からの指摘で直す（実機での確認は、完了の条件にしない）。Windows の手順は、日本語の設定画面を撮った画像を使い、入力欄が空の画像の上に、PC から読んだ実際の値を文字で重ねる。例の値を写し込むと、下の表の値と食い違うため。
- 画像は、GitHub Actions の Windows 11（`windows-11-arm`）に日本語の部品を入れて撮った（`ui/windows-ip-*.png`）。撮影用の workflow は消してある。撮り直すときは、`feature/rerun-and-progress` の履歴の `tmp-windows-shots.yml` を使う。

## Risks / Trade-offs

- [発行元の鍵が PC から盗まれると、それを信頼した iPhone の通信を盗み見られるおそれがある] → 名前の制限で LAN とその PC に限る。制限が効くことは、テストで OpenSSL による検証で確かめる（iPhone での動きは未確認のまま公開する）。消し方をページに書く。
- [IP アドレスが変わると、ホーム画面のアプリが開けなくなる] → 事前準備で固定する。変わった場合は、証明書は入れ直さずに、ホーム画面への追加からやり直せる。
- [手動のアドレスが、ルーターの配る範囲と重なり、ほかの機器とぶつかる] → ページに書き、自動に戻す方法を示す。
- [ノート PC を別のネットワークで使うとつながらない] → 同じく、自動に戻す方法を示す。
- [認証が無いので、LAN の誰でも通知を登録でき、題名を見られる] → 今の画面と同じ範囲（状況の一覧で題名が見える）とし、文書に書く。
- [Docker 版の自己署名の SSL で開くと、手順は出るが通知は使えない] → 切り替えを押したときの失敗で、信頼される証明書が要ることを示す。
- [iOS と Windows の画面は版で変わる] → ページに Windows の画像を撮った版を書き、指摘があれば直す。
- [上書きの間は、前のファイルと新しいファイルの両方の容量が要る] → 文書に書く。
- [再実行で拡張子が変わると（配信元の形式の変化など）、前のファイルが残る] → 文書に書く。
- [一時フォルダの分だけ道のりが長くなり、Windows の長さの上限に近づく] → 名前を短くし、長い名前でのテストを足す。
- [移動の途中で失敗すると、一部だけが新しくなる] → 失敗として記録し、もう一度実行できる。
- [字幕などの小さな取得で、バーが一瞬戻る] → 実装時に出力を確かめ、段階を「その他」にする。
- [合成や取得が短いと、3 秒の更新の間に終わって表示されない] → 許容する。
- [yt-dlp の自動更新で出力の形が変わる] → 読めない行は無視し、ダウンロードは続ける。

## Migration Plan

記録と設定は項目が増えるだけで、移行は要らない。Windows 版は、更新しても SSL は無効のまま。戻すときは前の版のイメージにすればよい。戻すと、待機中の再実行は番号を付けずに同じ名前で保存しようとし、yt-dlp は既存のファイルを取り直さない。
