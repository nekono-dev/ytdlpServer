# Windows 版

[使い方の目次](README.md)

Windows の PC で、Docker を使わずに ytdlp Server を動かすアプリ。通知領域（画面の右下の、時計の近く）に常駐し、スマートフォンなど、同じ LAN の端末から使える。Windows 10 以降の 64 ビット版で動く。

> **注意**: 画面と API には認証が無い。同じ LAN の端末なら、だれでも使える。LAN の外からの接続は受け付けないので、外から使うときは [Docker 版](install.md)と [Cloudflare Access](cloudflare.md) を使う。

## 1. yt-dlp などを用意する

アプリには含まれないので、自分で用意する。winget（Windows 11 と、新しい Windows 10 に入っている、アプリを入れるための仕組み）が使える PC では、[設定画面のボタン](#3-設定する)で入れられるので、この章は飛ばしてよい。

自分で取得するなら、次の章で置く `ytdlp-server.exe` と同じフォルダに入れると、設定を書かずに使える。ほかの場所に置くなら、PATH を通すか、設定ファイルに場所を書く。

| ソフトウェア | 必要か | 入手先 |
| --- | --- | --- |
| yt-dlp（`yt-dlp.exe`） | 必須 | [yt-dlp の Releases](https://github.com/yt-dlp/yt-dlp/releases/latest) |
| ffmpeg（`ffmpeg.exe`・`ffprobe.exe`） | ほぼ必須。無いと、映像と音声を 1 つにまとめられず、画質が下がるか失敗する | [ffmpeg の公式サイト](https://ffmpeg.org/download.html#build-windows) |
| deno（`deno.exe`） | YouTube を使うなら必要。YouTube は、動画の本当のアドレスを、ページの中のプログラム（JavaScript）で計算させる。その計算に使う。無いと `Requested format is not available` で失敗する | [deno の Releases](https://github.com/denoland/deno/releases/latest) |

サイトへのログインには、PC に入っている Chrome か Edge を使う。

## 2. アプリを置く

1. [Releases](https://github.com/nekono-dev/ytdlpServer/releases) から `ytdlp-server-windows-x64-<版>.zip` を取得する。
2. zip を右クリックして「すべて展開」し、できたフォルダを、消さない場所（例: `C:\Tools\ytdlp-server`）に置く。設定ファイルを同じフォルダに作るので、`C:\Program Files` のような、書き込みに管理者の権限が要る場所は避ける。
3. `yt-dlp.exe`・`ffmpeg.exe`・`ffprobe.exe`・`deno.exe` を、`ytdlp-server.exe` と同じフォルダに入れる（winget で入れるなら要らない）。
4. `ytdlp-server.exe` を実行する。管理者の権限は要らない。

「Windows によって PC が保護されました」と出たら、「詳細情報」→「実行」を選ぶ。アプリに署名が無いために出る。

## 3. 設定する

`yt-dlp.exe`・`ffmpeg.exe`・`deno.exe` を同じフォルダに入れていれば、設定をしなくても動き始める。動画は、`ytdlp-server.exe` と同じ場所の `download` フォルダに保存される。

見つからないものがあると、設定画面が開く。足りないものの「winget でインストール」を押すか、入手先から取得して「参照...」で場所を選び、「保存して再起動」を押す。後から変えるときは、通知領域のアイコンを右クリックし、「設定」を選ぶ。アイコンが見えないときは、`^` を押すと出てくる。

アイコンに赤い印が付いていたら、足りないものか、設定の誤りがある。マウスを乗せると理由が分かる。

### winget 版への変更

自分で置いた yt-dlp・ffmpeg・deno は、設定画面の「winget版に変更」で、winget で入れたものに置き換えられる。winget 版は、設定画面から更新できる。

押すと、消すファイルの場所が出るので、確かめてから続ける。winget 版が入った後に、今のファイルを消す（ffmpeg は、同じフォルダの `ffprobe.exe` も）。**元には戻せない**。入れられなかったときは、何も消さない。winget が使えない PC では、これらのボタンは出ない。

### 設定ファイル

設定は、`ytdlp-server.exe` と同じフォルダの `config.toml` に保存される。メモ帳などで直接書き換えたときは、保存して「再起動」を選ぶ。パスは `'C:\Tools\yt-dlp.exe'` のように、一重引用符 `'` で囲む。

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `yt_dlp`・`ffmpeg`・`deno` | 空 | exe の場所。空なら、`ytdlp-server.exe` と同じフォルダ、winget で入れた場所、PATH の通った場所の順に探す |
| `download_dir` | 空 | 保存先のフォルダ。NAS は `'\\nas\videos'` のように書ける。空なら、`ytdlp-server.exe` と同じ場所の `download` フォルダ |
| `browser` | 空 | ログインに使うブラウザの exe。空なら、Chrome、Edge の順に探す |
| `port` | `8080` | 画面を開くときのポート番号 |
| `max_downloads` | `1` | 同時にダウンロードする数（10 まで） |
| `retry_count` | `5` | 失敗したダウンロードを、続けて試す回数 |
| `allowed_hosts` | `[]` | PC を、IP アドレスと PC の名前のほかに呼ぶ名前。例: `['media.example.com']` |
| `check_updates` | `true` | 新しい版が出たら知らせるか。止めるなら `false` |
| `auto_update` | `false` | winget で入れた yt-dlp・ffmpeg・deno を、自動で更新するか。するなら `true` |

PATH を変えたときは、「終了」を選び、もう一度実行する。

## 4. ファイアウォールで許可する

初めて動いたとき、Windows が通信を許可するか尋ねる。**プライベート ネットワークだけ**にチェックを付けて許可する（管理者の権限が要る）。パブリック ネットワークは許可しない。

断った場合や、LAN の端末から開けない場合は、次を確かめる。

- 「設定」→「ネットワークとインターネット」で、つないでいるネットワークが「プライベート ネットワーク」になっている。
- 「Windows セキュリティ」→「ファイアウォールとネットワーク保護」→「ファイアウォールによるアプリケーションの許可」で、`ytdlp-server` の「プライベート」にチェックが付いている。

## 5. 使う

PC では、アイコンを押すと画面が開く。スマートフォンでは、`http://<PC の IP アドレス>:8080/` を開く。アドレスは、アイコンにマウスを乗せると出る。使い方は [画面で操作する](webui.md)、API は [API でダウンロードする](download.md)と同じ。

| メニュー | 動き |
| --- | --- |
| 画面を開く | PC のブラウザで画面を開く |
| 設定 | 設定画面を開く |
| 保存先を開く・ログを開く | フォルダを開く |
| サインイン時に起動 | PC にサインインしたとき、自動で動かす。初めて動いたときに有効になる |
| 再起動 | 設定を読み直して動かし直す |
| 終了 | 実行中のダウンロードも止める。止めたものは、次に動かしたときに続きから行う |

PC がスリープしている間は動かない。いつでも使うなら、「設定」→「システム」→「電源」で、スリープを「なし」にする。画面が消えていても、ロックしていても動く。サインアウトすると止まる。

### サイトへのログイン

操作は [Docker 版と同じ](webui.md)。違うのは次の点。

- ログインの間、PC の画面にも Chrome か Edge の窓が出る。普段使っているブラウザの窓やデータとは別で、保存か中止をすると閉じる。
- 2 本の指での拡大と、つまんで動かす操作（スライダーなど）はできない。

画面からログインできないサイトは、cookie のファイルを自分で置ける。普段のブラウザから Netscape 形式（`cookies.txt` の形）で書き出し、`%LOCALAPPDATA%\ytdlpServer\cookies\` に `<サイト名>.txt` の名前で置く。サイト名は `youtube`・`niconico`・`instagram`・`x`・`bilibili` か、画面で追加した名前。アプリの再起動は要らない。cookie はパスワードと同じように扱い、人に渡さない。

## 更新する

yt-dlp・ffmpeg・deno とアプリ自身に新しい版が出ると、Windows の通知で知らせる。設定画面にも、新しい版と今の版が出る。確認は 1 日 1 回で、GitHub と gyan.dev（ffmpeg の配布元の 1 つ）に問い合わせる。止めるときは、設定画面の「詳細設定」でチェックを外す。

動画を取得できなくなったら、まず yt-dlp を新しくする。

- **winget で入れた yt-dlp・ffmpeg・deno**: 設定画面の「更新」を押す。アプリの再起動は要らない。ダウンロードの実行中は押せない。「詳細設定」の「自動で更新する」にチェックを付けると、新しい版が出たときに、ダウンロードしていない間に更新し、終わったら知らせる。winget に新しい版が載るのは、配布元より数時間から 1 日ほど遅い。
- **自分で置いた yt-dlp・ffmpeg・deno**: 入手先から取得し、上書きする。ダウンロードの実行中は上書きできない。または「winget版に変更」を押す。ffmpeg の開発版は番号で比べられないため、新しい版があっても知らせない。
- **アプリ**: メニューの「終了」で止め、フォルダの中の `_internal` と `licenses` を消してから、新しい zip の中身を上書きで置いて実行する。**フォルダごと消さない**。設定（`config.toml`）、`download` フォルダの動画、一緒に入れた `yt-dlp.exe` なども消える。

## データの置き場

設定（`config.toml`）は、`ytdlp-server.exe` と同じフォルダにある。ほかのデータは `%LOCALAPPDATA%\ytdlpServer\` に入っている（エクスプローラーのアドレス欄に、そのまま貼り付けると開く）。

| 名前 | 内容 |
| --- | --- |
| `data.db` | 順番待ち、予約、記録（30 日で消える） |
| `cookies\` | サイトの cookie |
| `settings\` | サイトごとの設定 |
| `updates.json` | 新しい版を確認した結果 |
| `logs\` | ログ（合計 25 MB まで） |

やめるときは、メニューの「サインイン時に起動」のチェックを外して「終了」し、アプリのフォルダとこのフォルダを消す。既定の `download` フォルダに保存した動画は、先に別の場所へ移す。

## Docker 版との違い

- LAN の外、VPN（100.64.0.0/10 のアドレスなど）、IPv6 では使えない。HTTPS にもできない。
- YouTube に証明用のトークン（PO Token）を送る仕組みが無い。取得できない動画や画質がある。
- AVIF 形式のサムネイルは表示されない。
- Windows で使えない名前（`CON` など）や長すぎる名前は、使える名前に直して保存する。

## ライセンスと利用条件

ytdlp Server 本体は [BSD Zero Clause License](../license_ja.md)。zip に入っているほかのソフトウェアの一覧は `THIRD-PARTY-NOTICES.md`、それぞれの著作権表示とライセンスの本文は `licenses` フォルダにある。

- 通知領域の表示には pystray を使っている。pystray には GNU LGPL v3 が適用される。利用者が差し替えられるよう、`_internal\pystray` にソースのまま入れてある。そのための改変と解析を、本アプリは禁じない。
- Microsoft の実行時部品（`vcruntime140.dll` など）には、Microsoft の条件が適用される。Windows 以外で動かすために配らない、などの条件がある。使う前と、zip を人に渡す前に、`licenses\microsoft-runtime\microsoft-runtime.txt` を読む。
- yt-dlp・ffmpeg・deno・ブラウザは含まれない。それぞれの配布元の条件に従う。
