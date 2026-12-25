# Design

## Context

動機と再現の結果は proposal.md を参照。設計に関わる現状は次のとおり。

- `options` は空白で区切るだけで、引用符は解釈しない。区切った語をそのまま yt-dlp へ渡す。
- 検査は `services/common/cookies.py` の `check_options` が行い、API の `parse_request`（`/download` と `/schedule` の共通の入口）から呼ぶ。worker は検査しない。
- worker は、利用者の `options` の後ろに `-o <保存先>` を付ける。
- yt-dlp は自動で更新されるため、オプションは後から増えうる。
- API に認証は無く、LAN の中だけで使う。Cloudflare Tunnel を使う場合は、Cloudflare 側の認証で利用者を絞る。

## Goals / Non-Goals

**Goals:**

- yt-dlp が更新されても、確かめていないオプションが使えるようにならない
- 使い方に載せている指定を変えない

**Non-Goals:**

- API への認証の追加、コンテナを root 以外で動かすこと
- URL の宛先の制限（LAN 内のサーバへの要求など）
- 許可リストを設定で変えられるようにすること（必要になったら別の変更で扱う）

## Decisions

### 1. 拒否リストではなく許可リストにする

現行の yt-dlp の全オプション（別名を含む 281 個）で両方式を試作して比べた。

- 拒否リストは、自動更新で危険なオプションが増えると、気づかないまま通る。許可リストは、一覧に足すまで通らない。
- 拒否リストでは、省略形・まとめた形・値との区別を推測する処理が要る。許可リストは、名前の一致と値の数だけで判定できる。
- 一覧に漏れがあった場合、拒否リストでは安全上の穴になり、許可リストでは 400 になるだけで済む。

### 2. 許可するオプション

| 分類                     | 値を取らない                                                                                                                                                                                                      | 値を取る                                                                                                                                                                |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 形式の選択               | `--prefer-free-formats` `--audio-multistreams` `--video-multistreams`                                                                                                                                             | `-f` `--format` `-S` `--format-sort` `-t` `--preset-alias`                                                                                                              |
| 変換                     | `-x` `--extract-audio`                                                                                                                                                                                            | `--merge-output-format` `--remux-video` `--recode-video` `--audio-format` `--audio-quality`                                                                             |
| 字幕・画像・付加情報     | `--write-subs` `--write-auto-subs` `--write-thumbnail` `--write-description` `--write-info-json` `--embed-subs` `--embed-thumbnail` `--embed-metadata` `--embed-chapters`                                          | `--sub-langs` `--sub-format` `--convert-subs` `--convert-thumbnails`                                                                                                    |
| 対象の選択               | `--no-playlist` `--yes-playlist` `--live-from-start`                                                                                                                                                              | `-I` `--playlist-items` `--match-filters` `--download-sections` `--sponsorblock-mark` `--sponsorblock-remove`                                                           |
| ファイルの扱い           | `--force-overwrites` `-w` `--no-overwrites` `--no-part` `--no-mtime` `--windows-filenames` `--restrict-filenames`                                                                                                  | `--trim-filenames`                                                                                                                                                      |
| 通信                     | `-4` `--force-ipv4` `-6` `--force-ipv6`                                                                                                                                                                           | `-N` `--concurrent-fragments` `-r` `--limit-rate` `-R` `--retries` `--fragment-retries` `--sleep-interval` `--sleep-requests` `--proxy` `--add-headers`                  |
| サイトごとの指定         |                                                                                                                                                                                                                   | `--extractor-args` `--video-password`                                                                                                                                   |

載せる条件は、プログラムを起動・読み込みしない、パスを指定できない、サーバの認証情報やファイルを読まない、の 3 つすべてを満たすこと。使う理由があるものだけを載せ、条件を満たすだけでは載せない。

`-P`（`--paths`）は今のテストが受け入れを確かめているが、保存先が絶対パスのため効果が無く、パスを指定するものなので載せない。

### 3. 値の数を一覧に持ち、先頭から順に読む

値を取るオプションの直後の語は、`-` で始まっていても値として読み飛ばす。yt-dlp も同じ読み方をする。`-f --exec …` などで、`--exec` が値として扱われ、実行されないことを確かめた。

一覧の値の数が yt-dlp と食い違うと、値のつもりの語がオプションとして働きうる。そのため、イメージの yt-dlp と一覧を照らし合わせる確認を作業に含める。

### 4. 検査を `services/common/ytdlp_options.py` へ移し、API と worker の両方で使う

対象がログイン情報だけではなくなるため、cookie の処理から、オプションの処理を置くファイルへ移す。

worker でも検査するのは、更新前に Redis へ積まれたジョブと予約が、API の入口を通らないため。worker では、保存先の検査（`InvalidDestinationError`）と同じ流れで失敗として記録する。サーバが自分で付ける `--cookies` や `-o` は、利用者の `options` ではないので検査しない。

### 5. 応答には、値を除いた名前だけを出す

長いオプションは `=` より前、短いオプションは先頭の 2 文字だけを示す。オプションではない語は、内容を示さず、値の無い語があることだけを伝える。

### 6. `url` は先頭の `-` だけを見て拒否する

yt-dlp は `-` で始まる語をオプションとして読む。`options` と同じ 3 か所（受け付け時、予約の実行時、worker の実行直前）で検査する。

別案: yt-dlp へ渡すときに `--` を前に置く。オプションとしては読まれなくなるが、正しい URL ではないため解析に失敗するだけで、更新確認の依頼も余分に走る。受け付け時に理由を返せる拒否を採る。

## Risks / Trade-offs

- [今まで使えたオプションが 400 になる] → 応答に名前を示し、使えるオプションの一覧を使い方に載せる。足りないものは、載せる条件を確かめて一覧に足す。
- [古い別名（`--add-metadata` など）や連結形が使えない] → 使い方に、正式な名前で書くことを明記する。
- [yt-dlp の更新で、許可したオプションの意味や値の数が変わる] → 起こりにくいが防げない。一覧を見直すときに照合し直す。
- [許可されない指定を含む古いジョブが、再試行の上限まで繰り返し失敗する] → yt-dlp を起動しないので負荷は小さい。上限（`RETRY_COUNT`）で止まる。

## Migration Plan

1. イメージを作り直して入れ替える（`docker compose up -d --build`）。データの移行は無い。
2. 戻す場合は、前の版のイメージに入れ替える。Redis のデータの形は変わらない。
