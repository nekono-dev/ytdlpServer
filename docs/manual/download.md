# API でダウンロードする

[使い方の目次](README.md)

`/download` に POST する。ブラウザから使う場合は[画面で操作する](webui.md)を参照。

```sh
curl -H "Content-Type: application/json" -X POST "http://<IPアドレス>:5000/download" \
  -d '{"url": "https://www.youtube.com/watch?v=XXXXXXXXXX", "options": "--format bv*+ba/best", "savedir": "unsorted"}'
```

HTTPS（nginx）の場合は URL を `https://<IPアドレス>/download` にし、`curl` に `-k` を付ける。

保存先に同じ名前のファイルがあるときは、既存のファイルを上書きせず、名前の末尾に連番を付けて保存する（`動画.mp4` がある場合は `動画 (1).mp4`）。

iOS ショートカットなどを作成すると楽に操作できる。

<details><summary>image</summary>

![iOS Shortcut example](../../.github/images/image.png)

</details>

## リクエストの項目

| 項目         | 型     | 内容                                                                                                                         |
| ------------ | ------ | ---------------------------------------------------------------------------------------------------------------------------- |
| url          | string | ダウンロードする動画の URL。`-` で始まるものは使えない（400 になる）                                                                                                   |
| options      | string | yt-dlp のオプション                                                                                                          |
| savedir      | string | 保存先のサブディレクトリ（指定した場合、作成して保存する）。`.` と `..` は使えない（400 になる）                               |
| namefield    | string | 保存ファイル名のテンプレート（例: `%(title)s-%(id)s`）                                                                       |
| auth_profile | string | 使う cookie プロファイル名。省略すると URL のサイトから自動で選ぶ（[ログインが必要な動画](login.md)） |

`namefield` は yt-dlp の `%(key)s` 形式で指定する。拡張子は自動で付く。

## オプションの例

`options` には yt-dlp のオプションを指定する。

| やりたいこと                     | オプション                                                                              |
| -------------------------------- | --------------------------------------------------------------------------------------- |
| YouTube の音声を日本語にする     | `-f bestaudio[ext=m4a][language^=ja]`                                                 |
| タイトル等を日本語の翻訳にする   | `--extractor-args youtube:lang=ja`（音声は変わらない）                                  |
| ファイル名の文字化けを防ぐ       | `--windows-filenames`                                                                   |
| ログインして取得する             | `options` ではなく cookie プロファイルを使う（[ログインが必要な動画](login.md)） |
| 出力形式を mp4 にする            | `--merge-output-format mp4`                                                             |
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
