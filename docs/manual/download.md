# API でダウンロードする

[使い方の目次](README.md)

`/download` に POST する。ブラウザから使う場合は[画面で操作する](webui.md)を参照。

```sh
curl -H "Content-Type: application/json" -X POST "http://<IPアドレス>:5000/download" \
  -d '{"url": "https://www.youtube.com/watch?v=XXXXXXXXXX", "options": "--format bv*+ba/best", "savedir": "unsorted"}'
```

HTTPS（nginx）の場合は URL を `https://<IPアドレス>/download` にし、`curl` に `-k` を付ける。

保存先に同じ名前のファイルがあるときは、既存のファイルを上書きせず、名前の末尾に `_` と 3 桁の連番を付けて保存する（`動画.mp4` がある場合は `動画_001.mp4`、次は `動画_002.mp4`）。

## リクエストの項目

| 項目         | 型     | 内容                                                                                                                         |
| ------------ | ------ | ---------------------------------------------------------------------------------------------------------------------------- |
| url          | string | ダウンロードする動画の URL。`-` で始まるものは使えない（400 になる）                                                                                                   |
| options      | string | yt-dlp のオプション                                                                                                          |
| savedir      | string | 保存先のサブディレクトリ（指定した場合、作成して保存する）。`.` と `..` は使えない（400 になる）                               |
| namefield    | string | 保存ファイル名のテンプレート（例: `%(title)s-%(id)s`）                                                                       |
| auth_profile | string | 使う cookie プロファイル名。省略すると URL のサイトから自動で選ぶ（[ログイン情報を指定する](#ログイン情報を指定する)） |
| module       | string | サイトごとの処理を書いた JSON を base64 にしたもの。省略すると標準のモジュールを使う（[モジュールを書く](#モジュールを書く)） |

`namefield` は yt-dlp の `%(key)s` 形式で指定する。拡張子は自動で付く。省略すると題名だけになる（画面から送るときは[規定値](webui.md#サイトごとに設定する)が使われる）。題名を取得できないときは、題名の代わりに動画の ID を使う。

## オプションの例

`options` には yt-dlp のオプションを指定する。

| やりたいこと                     | オプション                                                                              |
| -------------------------------- | --------------------------------------------------------------------------------------- |
| YouTube の音声を日本語にする     | `-f bestaudio[ext=m4a][language^=ja]`                                                 |
| タイトル等を日本語の翻訳にする   | `--extractor-args youtube:lang=ja`（音声は変わらない）                                  |
| ファイル名の文字化けを防ぐ       | `--windows-filenames`                                                                   |
| ログインして取得する             | `options` ではなく、保存した cookie を使う（[ログイン情報を指定する](#ログイン情報を指定する)） |
| 出力形式を mp4 にする            | `--merge-output-format mp4`                                                             |
| 動画の URL からリスト全体を保存する | `--yes-playlist`（[リストの扱い](#プレイリストの扱い)） |
| コーデックを avc1 (mp4) にする   | `-f bestvideo[vcodec^=avc1][ext=mp4]`                                                 |
| 同じファイルを再ダウンロードする | `--force-overwrites`                                                                    |

### 書き方の決まり

- 空白で区切るだけで、引用符は解釈しない。値を引用符で囲まずに書く。値に空白を含むオプションは指定できない。
- 下の表の名前をそのまま書く。省略形（`--merge-output`）、まとめた形（`-xk`）、短い名前に値をつなげた形（`-fworst`）は使えない。
- 値は空白で区切る。長い名前は `--format=worst` の形でもよい。
- 表に無いオプション、値の不足、余分な語があると、400 が返り、何も実行されない。

保存先とファイル名は、`-o` や `-P` ではなく `savedir` と `namefield` で指定する。

### 使えるオプション

| 分類 | 値を取らない | 値を取る |
| --- | --- | --- |
| 形式の選択 | `--prefer-free-formats` `--audio-multistreams` `--video-multistreams` | `-f` `--format` `-S` `--format-sort` `-t` `--preset-alias` |
| 変換 | `-x` `--extract-audio` | `--merge-output-format` `--remux-video` `--recode-video` `--audio-format` `--audio-quality` |
| 字幕・画像・付加情報 | `--write-subs` `--write-auto-subs` `--write-thumbnail` `--write-description` `--write-info-json` `--embed-subs` `--embed-thumbnail` `--embed-metadata` `--embed-chapters` | `--sub-langs` `--sub-format` `--convert-subs` `--convert-thumbnails` |
| 対象の選択 | `--no-playlist` `--yes-playlist` `--live-from-start` | `-I` `--playlist-items` `--match-filters` `--download-sections` `--sponsorblock-mark` `--sponsorblock-remove` |
| ファイルの扱い | `--force-overwrites` `-w` `--no-overwrites` `--no-part` `--no-mtime` `--windows-filenames` `--restrict-filenames` | `--trim-filenames` |
| 通信 | `-4` `--force-ipv4` `-6` `--force-ipv6` | `-N` `--concurrent-fragments` `-r` `--limit-rate` `-R` `--retries` `--fragment-retries` `--sleep-interval` `--sleep-requests` `--proxy` `--add-headers` |
| サイトごとの指定 |  | `--extractor-args` `--video-password` |

安全のため、使えるものを限っている。`--exec` や `--config-locations` のように、サーバ上でコマンドを実行したり、ファイルを読み書きしたりできるオプションは使えない。

### 自動で付くオプション

次のオプションは、書かなくても付く。

| オプション | 付く条件と働き |
| --- | --- |
| `--no-playlist` | 常に付く。動画とプレイリストの両方を指す URL で、その動画だけを保存する |
| `--extractor-args youtube:player_client=default,mweb` | YouTube で取得できる動画を増やす。`youtube:` に別の値を書いたときは、そこに足される。`player_client` を書いたときは付かない |
| `--extractor-args youtubepot-bgutilhttp:base_url=…` | YouTube が求める確認用の情報（PO Token）を、付属のサービスから受け取る |
| `--js-runtimes node` | YouTube の解析に使うプログラムを指定する |
| `--add-headers User-Agent:yt-dlp` | Bilibili の動画と短縮 URL で付く（標準の[モジュール](#モジュールを書く)）。ブラウザを名乗ると Bilibili に拒まれるため |
| `--cookies` | cookie を保存したサイト、または `auth_profile` を指定したときに付く |
| `-o` | `savedir` と `namefield` から作った保存先 |
| `--no-progress`、`-j`、`--flat-playlist` | 内部の処理のためのもの（後の 2 つは解析だけ）。保存される内容は変わらない |

### プレイリストの扱い

| URL | 保存されるもの |
| --- | --- |
| 動画とプレイリストの両方を指す（`watch?v=…&list=…`） | その動画だけ。`--yes-playlist` を付けると全部 |
| プレイリストだけを指す（`playlist?list=…`） | 全部 |

## モジュールを書く

モジュールは、yt-dlp に渡す前に、サイトごとに URL を直したりオプションを足したりする処理を書いた JSON。Bilibili の標準のモジュールは次のとおり。

```json
{
  "version": 1,
  "steps": [
    {"hosts": ["bilibili.com", "www.bilibili.com"], "path": "/{lang}/video/{rest+}", "set_path": "/video/{rest}"},
    {"hosts": ["bilibili.com", "www.bilibili.com"], "path": "/video/{rest+}", "options": ["--add-headers", "User-Agent:yt-dlp"]},
    {"hosts": ["b23.tv"], "path": "/{rest+}", "options": ["--add-headers", "User-Agent:yt-dlp"]}
  ]
}
```

`steps` を上から順に試し、`hosts` と `path` の両方に合ったものを行う。次の処理は、書き換えた後の URL で試す。

| 項目       | 必須 | 内容 |
| ---------- | ---- | ---- |
| `hosts`    | ○    | 対象のホスト名（小文字）。完全に一致したものだけで、下位のドメインには合わない |
| `path`     | ○    | 対象のパスの形。`{名前}` は `/` で区切った 1 つ分、`{名前+}` は残り全部（最後にだけ書ける）。名前は小文字の英字と `_` |
| `set_path` |      | 書き換え後のパス。`path` の名前を `{名前}` で使える。ホスト名と `?` より後は変わらない |
| `options`  |      | 足すオプション。名前と値を 1 語ずつ並べる。[使えるオプション](#使えるオプション)は `options` の項目と同じ |

- `set_path` と `options` の、少なくとも一方が要る。
- 同じオプションを依頼の `options` にも書いたときは、依頼のものを使う。
- 送った URL に合った `options` は、解析で URL が変わった後の保存にも付く。
- `module` を付けると、標準のモジュールは使わない。`"steps": []` なら何もしない。
- 誤りがあると 400 が返り、何も実行されない。大きさは 16KB まで。
- 指定した内容は、予約と、失敗したときの再試行にも使われる。
- base64 は暗号化ではなく、内容はサーバの記録に残る。パスワードなどを書かない。

`module.json` に書いて送る例:

```sh
curl -H "Content-Type: application/json" -X POST "http://<IPアドレス>:5000/download" \
  -d "{\"url\": \"https://www.bilibili.com/ja/video/BVXXXXXXXXXX\", \"module\": \"$(base64 < module.json | tr -d '\n')\"}"
```

## ログイン情報を指定する

先に、[画面でログイン](webui.md#ログインが必要なサイトを使う)して cookie を保存しておく。サイトごとに保存した cookie を **プロファイル** と呼ぶ。

URL のサイトに合うプロファイルが自動で使われるため、普段は何も指定しなくてよい。別のものを使うときだけ、`auth_profile` に[名前](webui.md#ログインが必要なサイトを使う)を指定する（自動の選択より優先）。`/schedule` でも指定できる。

```sh
curl -H "Content-Type: application/json" -X POST "http://<IPアドレス>:5000/download" \
  -d '{"url": "https://www.nicovideo.jp/watch/sm00000000", "auth_profile": "niconico"}'
```

- `options` には、`-u`・`-p`（`--username`・`--password`）、`--cookies`、`--netrc` などのログイン情報を指定できない（400 になる）。
- cookie が無い、または期限が切れていてログインが必要なときは、[401 の応答](api.md#ログインが必要な場合の応答401)が返る。

## 後でまとめてダウンロードする

URL を保存だけしておき、後からまとめて実行できる。項目は `/download` と同じ。

```sh
# 保存する
curl -H "Content-Type: application/json" -X POST "http://<IPアドレス>:5000/schedule" \
  -d '{"url": "https://www.youtube.com/watch?v=XXXXXXXXXX"}'

# 保存した一覧を見る
curl "http://<IPアドレス>:5000/schedule"

# すべて実行する（2 件だけなら {"count": 2}）
curl -H "Content-Type: application/json" -X POST "http://<IPアドレス>:5000/download/scheduled" -d '{}'
```

- ログインが必要（401）になった予約は、削除されずに残り、そこで処理が止まる。
- それ以外の理由で失敗した予約は、Redis の `ytdlp:requests:failed` に退避され、残りの処理は続く（応答の `failed` が退避した件数）。

## 失敗したダウンロードを再試行する

失敗したジョブは自動で再試行され、上限（`RETRY_COUNT`、既定 5 回）に達すると止まる。止まったジョブは、次のリクエストで再び実行される。

```sh
# 失敗したジョブをすべて再試行する
curl -X POST "http://<IPアドレス>:5000/download/retry"

# 指定したジョブだけを再試行する
curl -H "Content-Type: application/json" -X POST "http://<IPアドレス>:5000/download/retry" \
  -d '{"ids": ["<ジョブ id>"]}'
```

- ジョブ id は、[状況の一覧](api.md#状況の一覧)（`GET /jobs`）の `id`。
- 応答の `count` は、再試行の対象に戻した件数。失敗ジョブに無い id は無視される。
- ログイン待ちのジョブは、cookie を更新するまで実行されない。

## iOS のショートカットから送る

「ショートカット」アプリで作ると、動画のアプリや Safari の共有ボタンから、URL を直接送れる。

1. 新しいショートカットを作り、詳細の設定で「共有シートに表示」を有効にする。受け取るものは「URL」にする。
2. 「URL の内容を取得」のアクションを加え、次のように設定する。

   | 欄         | 値                                                                |
   | ---------- | ----------------------------------------------------------------- |
   | URL        | `http://<IPアドレス>:5000/download`                               |
   | 方法       | `POST`                                                            |
   | 本文を要求 | `JSON`                                                            |

3. JSON に、次のキーを加える。

   | キー      | 種類     | 値                                                              |
   | --------- | -------- | --------------------------------------------------------------- |
   | `url`     | テキスト | 「ショートカットの入力」（変数）                                |
   | `options` | テキスト | 例: `--windows-filenames --merge-output-format mp4`（省略できる） |
   | `savedir` | テキスト | 例: `unsorted`（省略できる）                                    |
   | `async`   | ブール値 | `真`（解析の終わりを待たずに応答する）                          |

- 画面で決めたサイトの設定は適用されない。必要なオプションはここに書く。
- `async` を付けると、ログインが必要なときや解析に失敗したときも、その場では分からない。画面の「状況」で確かめる。
- 外から使うときは、URL を `https://<ホスト名>/download` にし、「ヘッダ」に [Access のサービストークン](cloudflare.md#api-やショートカットから使う)を加える。
