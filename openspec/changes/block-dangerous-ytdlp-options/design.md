# Design

## Context

動機と再現の結果は proposal.md を参照。設計に関わる現状は次のとおり。

- `options` は空白で区切るだけで、引用符は解釈しない。区切った語をそのまま yt-dlp へ渡す。
- 検査は `services/common/cookies.py` の `check_options` が行い、API の `parse_request`（`/download` と `/schedule` の共通の入口）から呼ぶ。worker は検査しない。
- yt-dlp は、長いオプションの省略形を、1 つに決まる限り受け付ける。
- worker は、利用者の `options` の後ろに `-o <保存先>` を付ける。種類を指定しない `-o` はこれで上書きされるが、`-o infojson:…` のような種類つきの指定は残る。
- yt-dlp は自動で更新されるため、オプションは後から増えうる。

## Goals / Non-Goals

**Goals:**

- 今の yt-dlp で確認した経路と、同じ種類の経路を塞ぐ
- 利用者が普段使う指定を変えない

**Non-Goals:**

- 許可するオプションだけを並べる方式への変更（方式は拒否リストと決定済み）
- API への認証の追加、コンテナを root 以外で動かすこと
- URL の宛先の制限（LAN 内のサーバへの要求など）
- オプションではない語（追加の URL になる）の扱い

## Decisions

### 1. 拒否するオプション

| 分類                         | オプション                                                                                                                                                                                                                     |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| コマンドの実行               | `--exec`、`--exec-before-download`、`--use-postprocessor`、`--netrc-cmd`                                                                                                                                                       |
| プログラム・設定の読み込み   | `--config-locations`、`--plugin-dirs`、`--ffmpeg-location`、`--js-runtimes`、`--remote-components`、`--downloader`、`--external-downloader`、`--alias`、`--update`、`--update-to`、`-U`                                        |
| 外部プログラムへの引数       | `--downloader-args`、`--external-downloader-args`、`--postprocessor-args`、`--ppa`                                                                                                                                             |
| 書き込み先の指定             | `--output`、`-o`、`--print-to-file`、`--download-archive`、`--cache-dir`                                                                                                                                                       |
| ファイルの読み取り           | `--batch-file`、`-a`、`--load-info-json`、`--enable-file-urls`                                                                                                                                                                 |
| 認証情報                     | `--cookies`、`--cookies-from-browser`、`--username`、`-u`、`--password`、`-p`、`--twofactor`、`-2`、`--netrc`、`-n`、`--netrc-location`、`--client-certificate`、`--client-certificate-key`、`--client-certificate-password` |

- `--js-runtimes`・`--postprocessor-args`・`--cache-dir`・`--batch-file`・`--enable-file-urls` は、確認に使った動画（直接の mp4）では害を再現できていない。プログラムやパスを指定できる点が同じなので、予防として含める。
- `--alias` は、新しい名前に別のオプションを隠せるため、この検査と両立しない。
- `-P`（`--paths`）は対象にしない。保存先が絶対パスなので効かないことを確かめた。
- `--video-password` と `--ap-*` は、サーバの認証情報に触れないため、今までどおり使える。

### 2. 省略形は「拒否するオプションの先頭と一致するか」で判定する

`=` より前の部分が、拒否するどれかのオプションの先頭と一致すれば拒否する。yt-dlp の全オプションの一覧を持たなくて済み、版が変わっても検査が緩まない。

代わりに、正式な名前がたまたま先頭と一致するもの（`--print` は `--print-to-file` の先頭）だけを例外として並べる。例外が足りない場合は、使えるはずのものが拒否される側に倒れる。

別案: yt-dlp の解析部品を読み込んで判定する。配布形式が単体の実行ファイルで、Python から読み込めない（確認済み）ため採らない。

### 3. まとめた短いオプションは 1 文字ずつ見て、値を取る文字で止める

`-4u` は `-4` と `-u` の組み合わせなので、先頭から 1 文字ずつ確かめる。値を取る短いオプション（`-I -N -r -R -P -t -O -f -S`）に当たったら、残りは値なので止める。知らない文字では止めずに続ける。

### 4. すべての語をオプションとして検査する

直前のオプションの値かどうかは判断しない。`-f -u` のような、値が拒否対象と同じ形の指定も拒否される。値かどうかを判断するには yt-dlp の全オプションの知識が要り、誤ると検査をすり抜けるため、厳しい側に倒す。

### 5. 検査を `services/common/ytdlp_options.py` へ移し、API と worker の両方で使う

対象がログイン情報だけではなくなるため、cookie の処理から、オプションの処理を置くファイルへ移す。

worker でも検査するのは、更新前に Redis へ積まれたジョブと予約が API の入口を通らないため。worker では、保存先の検査（`InvalidDestinationError`）と同じ流れで失敗として記録する。サーバが自分で付ける `--cookies` や `-o` は、利用者の `options` ではないので検査しない。

## Risks / Trade-offs

- [yt-dlp の更新で、危険なオプションが新しく増える] → 拒否リストの限界として残る。文書に明記し、LAN の中だけで使う前提も保つ。
- [`-o` や `--downloader-args` を使っている利用者の要求が 400 になる] → 応答にオプション名を示す。ファイル名は `namefield`、置き場は `savedir` で指定できることを使い方に書く。
- [拒否対象のジョブが、再試行の上限まで繰り返し失敗する] → yt-dlp を起動しないので負荷は小さい。上限（`RETRY_COUNT`）で止まる。

## Migration Plan

1. イメージを作り直して入れ替える（`docker compose up -d --build`）。データの移行は無い。
2. 戻す場合は、前の版のイメージに入れ替える。Redis のデータの形は変わらない。
