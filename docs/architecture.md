# アーキテクチャ

ytdlp Server の仕組みと、そうなっている理由をまとめる。操作の手順は[使い方](manual/README.md)、開発の手順は[開発ガイド](development.md)を参照。

## 全体像

受け付け（API）と実行（worker）を分け、間を Redis のキュー（順番待ちの列）でつなぐ。矢印は「呼び出す・読み書きする」向き。

```mermaid
flowchart LR
  client["クライアント"] -->|"POST /download"| api["api"]
  person["利用者のブラウザ"] -->|"画面"| web["web"]
  tunnel["cloudflare"] -->|"外部から"| web
  web -->|"API"| api
  web -->|"/login/"| browser["browser"]
  api -->|"読み書き"| settings[("settings/")]
  api -->|"ジョブを積む"| redis[("Redis")]
  dispatcher["dispatcher"] -->|"件数と状態を見る"| redis
  dispatcher -->|"起動・停止"| proxy["docker-proxy"]
  proxy -->|"コンテナを作る"| worker["worker"]
  worker -->|"取得・結果の記録"| redis
  worker -->|"保存"| store[("保存先")]
  browser -->|"保存"| cookies[("cookies/")]
  api -->|"参照・書き戻し"| cookies
  worker -->|"参照・書き戻し"| cookies
  dispatcher -->|"yt-dlp の更新"| github["GitHub"]
```

| 構成要素        | 役割                                                                                   | 実装                                              |
| --------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------- |
| web             | 入口。操作画面のファイルを配信し、API と browser へ中継する。別のサイトからの操作を拒否する | [services/web](../services/web)               |
| api             | 要求を検証し、yt-dlp で URL を解析して、動画ごとのジョブをキューへ積む。サイトの設定を持ち、状況の一覧を返す | [services/api](../services/api)                   |
| dispatcher      | 常駐。ジョブがあるときだけ worker を起動する。異常終了の後始末と yt-dlp の更新も行う   | [services/worker](../services/worker)             |
| worker          | ジョブを 1 件だけ実行して終了する。dispatcher と同じイメージ                           | [services/worker](../services/worker)             |
| browser         | ログイン用の Chromium を動かし、画面を利用者へ配信して、cookie を保存する              | [services/browser](../services/browser)           |
| Redis           | キュー、ジョブの記録、通知                                                             | 公式イメージ                                      |
| docker-proxy    | dispatcher が使える Docker の操作を、コンテナの起動・停止などに絞る                    | docker-socket-proxy                               |
| pot-provider    | YouTube が求める証明用トークン（PO Token）を発行する。api と worker の yt-dlp が使う   | bgutil                                            |
| redis-insight   | Redis の中身を見る画面                                                                 | 公式イメージ                                      |
| cloudflare      | Cloudflare Tunnel 構成だけ。外部から web へつなぐ                                      | 公式イメージ                                      |
| updater         | 有効にしたときだけ。main と外部のイメージの新しい版に、全体を合わせる                  | [services/updater](../services/updater)           |

api・worker・browser が共に使う処理は [services/common](../services/common) に 1 つだけ置き、イメージを作るときにそれぞれへコピーする。

| ファイル            | 内容                                                                 | 使う側              |
| ------------------- | -------------------------------------------------------------------- | ------------------- |
| `cookies.py`        | cookie プロファイルの保存・選択・状態の判定                          | api・worker・browser |
| `presets.json`      | 最初から選べるサイトの定義                                           | 同上                |
| `ytdlp_options.py`  | 使えるオプションの一覧（許可リスト）と検査、YouTube 向けの既定オプションの補完 | api・worker         |
| `site_modules.py`   | サイトごとの処理（モジュール）の検査と、URL・オプションへの適用      | api・worker         |
| `site_modules.json` | 標準のモジュール。サイトの名前ごとに置く                             | 同上                |
| `store.py`          | キューと記録の保存先への接続。`redis://` なら Redis                  | api・worker・dispatcher |
| `local_store.py`    | Redis と同じ操作で、PC の中のファイル（SQLite）へ保存する。Windows 版が使う | Windows 版 |
| `ytdlp_process.py`  | yt-dlp のコマンドの組み立てと、起動・停止                            | api・worker         |
| `file_names.py`     | 保存先のフォルダ名とファイル名の決定。Windows では、使えない文字・名前・長さを直す | api・worker         |
| `files.py`          | 書きかけを見せないファイルの置き換え。Windows では、相手が開いている間は少し待つ | api・worker・browser |

## 入口

操作画面・API・ログイン用ブラウザを、web（nginx）が同じホスト名とポートで受ける。HTTPS 構成では、自己署名証明書の 443 番でも同じものを受ける。

| パス                                                       | 行き先                                              |
| ---------------------------------------------------------- | --------------------------------------------------- |
| `/download`・`/schedule`・`/auth`・`/jobs`・`/settings`    | api（パスはそのまま）                               |
| `/login/`                                                  | browser（`/login` を除いて渡す）。`/login/ws` は画面の配信と入力（WebSocket） |
| それ以外                                                   | 画面のファイル                                      |

- 別のサイトのページから来た要求（`Origin` が `Host` と違うもの）は、見るだけのもの（GET・HEAD）を除いて 403 にする。`/login/ws` は GET で始まるが、これも拒否する。`Origin` の無い要求（curl やショートカット）は通す。
- 行き先の名前は、起動時に固定せず引き直す。api や browser だけを作り直しても、web の再起動は要らない。

画面は、組み立ての工程が無い素の HTML・CSS・JavaScript（[services/web/src](../services/web/src)）。サイトの設定は画面が URL に当てはめ、`/download` の項目に入れて送る。api が自動で当てはめないのは、送る前に内容を見せるためと、API を直接呼ぶ人の結果を変えないため。

サイト固有の事情（URL の書き方や、名乗る User-Agent）は、コードに書かず、JSON の[モジュール](manual/download.md#モジュールを書く)に置く。標準のモジュールだけは、API を直接呼んだときにも使う。api の解析と worker の実行の直前に適用し、記録には送られた URL を残す。依頼で指定されたモジュールは予約とジョブの記録に持たせ、指定が無ければ、実行するときの標準を使う。処理の種類を増やすときは、`site_modules.py` の `ACTIONS` に検査と適用の組を足す。

画面は、端末にアプリとしてインストールできる（PWA）。名前とアイコンは `manifest.json` で示す。Service Worker（ページの裏で通信を代行し、画面を端末に保存する仕組み）は置かない。サーバにつながらないと使えない画面なので利点が小さく、古い画面が残ることや、Cloudflare Access の認証画面へ正しく移れないことの元になるため。

## Windows 版

Docker 版と同じコードを、1 つのプロセスのスレッドで動かす（[services/windows](../services/windows)）。違うのは、次の部分だけ。

| Docker 版 | Windows 版 | 理由 |
| --- | --- | --- |
| web（nginx） | `gateway.py`（aiohttp）。API は別のポートを開かず、プロセスの中で直接呼ぶ | 入口の確認を通らない経路を作らないため |
| Redis | `LocalStore`（SQLite のファイル） | Redis に公式の Windows 版が無いため |
| worker のコンテナ | スレッド（`thread_backend.py`） | Docker が無いため |
| `Xvfb` と Chromium | PC の Chrome か Edge（`windows_browser.py`） | 画面の無いブラウザは、サイトの人の確認に弾かれるため |
| compose と `.env` | exe と同じフォルダの `config.toml`（`app_config.py`）。環境変数に変えてから、共用のコードを読み込む | 共用のコードに、設定の読み方を 2 つ持たせないため |

- 入口は、通信相手が LAN 用の IPv4 アドレスか PC 自身のときだけ受け付ける。さらに `Host` が PC を指すことを確かめる。外部の名前の向き先を PC に変えたページからの操作は、`Origin` の確認だけでは防げないため。
- yt-dlp とブラウザは、Windows のジョブオブジェクト（まとめて止められるプロセスの組）に入れて起動する。アプリが異常終了しても、孫のプロセスまで止まる。
- 設定は、プロセスを起動し直して反映する。新しいプロセスは、前のプロセスが持つ印（ミューテックス）が消えるのを待ってから始まる。同じ印で、二重起動も防ぐ。
- 設定画面は、同じ exe を別のプロセスで動かす。通知領域の表示と画面の部品は、それぞれが 1 つのスレッドを占めるため。保存すると、動いているアプリへ再起動の合図を送る。
- 新しい版の確認は、常駐する側が 1 日 1 回行い、結果を `updates.json` に残す。設定画面はそれを読む。アプリ自身は GitHub の Release で確かめて通知し、winget で入れた yt-dlp・ffmpeg・deno は winget に確かめて設定画面に出す。winget 以外で入れたものは確かめない。
- 設定画面は、LAN から開くアドレスと QR コードも出す。動いているポートは、常駐する側が置く `port` ファイルから知る。
- yt-dlp・ffmpeg・deno の導入・更新・アンインストールは、winget に任せる（`winget.py`）。yt-dlp は動いている間も自分の exe を読むため、起動と入れ替えが重ならないよう、プロセスをまたぐ印で順番に行う（`exe_lock.py`）。入れ替えで場所が変わったら、次に yt-dlp を起動する直前に探し直す。
- 終了するとき、実行中のダウンロードは中断として記録し、次の起動で続きから行う。解析の途中のものは待たずに終わり、次の起動で「中断」の失敗になる。

## ダウンロードの流れ

```mermaid
sequenceDiagram
  participant c as クライアント
  participant a as api
  participant r as Redis
  participant d as dispatcher
  participant w as worker
  c->>a: POST /download
  a->>a: 検証し、yt-dlp で解析
  alt ログインが必要
    a-->>c: 401（ログイン画面の URL）
  else 解析に成功
    a->>r: 動画ごとにジョブを積み、通知
    a-->>c: 200
    r-->>d: 通知
    d->>w: 起動
    w->>r: ジョブを 1 件取り出す
    w->>w: yt-dlp で保存
    w->>r: 結果を記録して終了
  end
```

- `"async": true` を付けた要求では、api は内容を「受け付けの記録」として Redis に書き、すぐに 202 を返す。解析は api の中の少数のスレッド（`INTAKE_WORKERS`）が順に行う。成功すると、記録の削除とジョブの追加を 1 回の操作で行い、二重に積まれたり失われたりするのを防ぐ。失敗すると理由を記録し、再試行できる。画面は常にこの方法で送る。
- api が解析の途中で止まると、次の起動のときに、残っていた記録を「中断」の失敗にする。
- 動画とプレイリストの両方を指す URL では、その動画だけを対象にする（api が解析に `--no-playlist` を付ける。`--yes-playlist` で打ち消せる）。プレイリストだけを指す URL は、api の解析で 1 本ずつに分ける。worker は常に 1 本だけを保存する。
- dispatcher は通知だけに頼らず、30 秒ごとにもキューを確かめる。通知を取りこぼしてもジョブは止まらない。
- 同時に動く worker は `WORKER_MAX` まで。異常終了や起動の失敗が続くと、次の起動までの待ち時間を 5 秒から最大 60 秒まで延ばす。

### 進み具合

worker は yt-dlp に、ほかの出力と区別できる印を付けた行を出させ、1 行ずつ読んで、実行中の記録の `progress` に最大で 1 秒に 1 回書く。映像と音声の合成の割合は yt-dlp からは出ないため、ffmpeg に処理済みの時間をファイルへ書かせ、動画の長さで割る。読み取りや記録に失敗しても、ダウンロードは続ける。実行が終わると `progress` を空にする。

### サムネイル

- 解析の結果にある画像の URL を、ジョブの記録に入れておく。`GET /jobs` で一覧に出たときに、api が裏で取得し、小さな JPEG（最大 320×180）に作り直す。動画サイトの画像を画面から直接読まないのは、期限切れや、ほかのサイトでの表示を断られるのを避けるため。
- 置き場は api のコンテナの中だけで、動画の保存先は使わない。api を起動し直すと空になり、一覧を開いたときに取り直す。
- 30 秒ごとに Redis を確かめ、記録が消えたジョブの画像を消す。
- 取得先が LAN やほかのコンテナのアドレスなら、取得しない。失敗したものは、文字だけで示す。

### 保存するファイル名

題名の中の `/` や `:` など、ファイル名に使えない文字は `_` に置き換える。長い題名は 200 バイト（日本語でおよそ 66 文字）で切る。

保存先に同じ名前のファイル（拡張子は問わない）があれば、末尾に `_001` のように 3 桁の番号を付ける。決めた名前は Redis に予約し、同時に動く別のジョブと重ならないようにする。再試行では同じ名前を使うため、途中まで取得したファイルの続きから再開できる。

### 完了の再実行

完了の記録は、api が同じ id のジョブ（`overwrite` の印と、前の名前 `output_name` 付き）としてキューへ積み直し、記録を消す。この 2 つは 1 回の操作で行い、二重に積まれないようにする。

worker は `overwrite` のジョブを、保存先の中の一時フォルダ `.rerun-<8 文字>` に取得し、成功してから中のファイルを保存先の同じ名前へ移す。一時フォルダは、実行の前と後に必ず消す。yt-dlp の `--force-overwrites` は取得の前に前のファイルを消すため、使わない。失敗した再実行は、次回は最初から取り直す。

`savedir` は `DOWNLOAD_DIR` の外を指せない。api が `.` と `..` を拒否し、worker も実行前に確かめる。

## ジョブの状態

```mermaid
stateDiagram-v2
  [*] --> キュー: api が積む
  キュー --> in_progress: worker が取り出す
  in_progress --> completed: 成功
  in_progress --> failed: 失敗・中断
  failed --> in_progress: 再試行
```

- 失敗したジョブは、失敗回数が `RETRY_COUNT`（既定 5）に達するまで、新しいジョブより先に再試行する。
- ログインが必要で失敗したジョブは、cookie が更新されるまで再試行しない。
- 停止の指示で中断したジョブは、失敗回数に数えない。

### 記録を消すとき

- 消せるのは、一覧で完了か失敗と出るものだけ。画面と API の答えがずれないよう、一覧と同じ判定を使う。
- 失敗の記録は、worker が再試行のために同時に取り出すことがある。worker は記録の名前を変える操作で取り出し、api は 1 回の削除で消すため、どちらか一方だけが成功する。実行中の記録は消えない。
- そのジョブのファイル名の予約も解く。残すと、同じ動画を送り直したときに番号が付く。
- 画面の「取り消す」は、サーバへ送るのを 6 秒遅らせて実現する。画面が隠れるときは、すぐに送る。

### worker が途中で落ちたとき

worker は動いている間、有効期限付きの印（リース、60 秒）を Redis に置いて更新し続ける。印が消えたジョブは「実行する worker がいなくなった」とみなし、dispatcher が失敗として記録して再試行へ回す（失敗回数に数える）。

二重に実行・記録しないための決まりは次のとおり。

- ジョブの取り出しは、別のリストへ移す 1 回の操作で行う。取り出した直後に落ちてもジョブは失われず、キューの先頭へ戻る。
- worker は、印を更新できない状態が 60 秒続いたら、自分から実行を止める。
- 結果を書く前に、ジョブの持ち主が自分のままかを確かめる。

## cookie によるログイン

サイトごとの cookie を「プロファイル」として `cookies/<プロファイル名>.txt` に保存する。

1. 利用者が browser の画面でログインし、「保存」を押す。
2. browser は、対象サイトのドメインの cookie だけを取り出して保存し、Chromium とその履歴を捨てる。
3. api と worker は、URL のドメインに合うプロファイルを選び、cookie の写しを yt-dlp に渡す。yt-dlp が cookie を更新したときだけ、元のファイルへ書き戻す。

- yt-dlp がログインを求めたら、そのプロファイルに「失効」の印を付ける。印より新しい cookie が保存されれば、自動で有効に戻る。
- cookie の値は、Redis・応答・ログに出さない。ファイルは所有者だけが読める権限（0600）で保存する。

browser は、画面なしのモードではなく、仮想の画面の上で通常の Chromium を動かす。画面なしのブラウザは、人かどうかを確かめる仕組み（Cloudflare Turnstile など）に弾かれるため。同じ理由で、タイムゾーンと言語をサーバの所在地に合わせる。

## yt-dlp の更新

動画サイトの変更に追従するには、yt-dlp を新しく保つ必要がある。イメージを作り直さずに済むよう、dispatcher が更新する。

1. 6 時間ごと（失敗した後は 30 分後）と、api で解析に失敗したときに、GitHub の最新版を確かめる。解析の失敗による確認は、前回から 30 分以内なら行わない。
2. 新版を取得し、チェックサム（改ざん・破損の検査用の値）と版の番号を確かめる。署名の検証はしていない。
3. 共有ボリュームの `current` の参照先を、一度の操作で切り替える。実行中の処理には影響しない。

イメージにも作成時点の版が入っており、共有ボリュームが空のときに使う。

## 自動更新

yt-dlp 以外の構成要素を、main ブランチと外部のイメージの新しい版に合わせる（[services/updater](../services/updater)）。使い方は[自動で更新する](manual/operation.md#自動で更新する)を参照。

```mermaid
flowchart LR
  watch["updater（確認役、常駐）"] -->|"最新のコミットと CI の結果"| github["GitHub"]
  watch -->|"起動し、ログを写す"| run["実行役（使い捨て）"]
  run -->|"取り込み"| repo[("作業フォルダ")]
  run -->|"ビルド・入れ替え"| stack["全サービス（updater も含む）"]
```

- 確認役と実行役を分けるのは、`updater` 自身も入れ替えの対象のため。自分で入れ替えると、途中で自分が止まる。実行役は compose の管理の外で動き、作業フォルダをホストと同じパスで使う（compose の相対パスが、ホストのフォルダを正しく指すため）。
- 起動に使った compose ファイルとプロジェクト名は、自分のコンテナのラベルから知る。
- 手元の変更は、`git stash create` で写しを専用の参照（`refs/ytdlp-updater/local`）に残してから取り込み、当て直す。ぶつかるかは、作業フォルダを変えずに先に確かめる。git は、フォルダの持ち主の権限で動かす。
- ビルドを済ませてから作業が無くなるのを待ち、定義かイメージが変わったサービスだけを入れ替える。この判断を compose に任せないのは、ホストの compose と版が違うと、変わっていないものまで作り直すため。
- 外部のイメージは CI を通っていないので、1 つずつ入れ替えて確かめ、だめなものだけを戻す。`pot-provider` は、対になる yt-dlp の追加部品が入った api・dispatcher と一緒に作り直す。
- Redis は、古い版が新しい版のデータを読めないことがある。入れ替える直前にデータの写しを取り、戻すときに使う。入れ替えた後にデータが残っていなければ、失敗とみなす。
- 途中で止まっても続きが分かるよう、進み具合を `.git/ytdlp-updater/state.json` に書く。次に動いたとき、確認役が元の版へ戻してからやり直す。

## データの置き場

| データ                   | 置き場                                      | 書く側             |
| ------------------------ | ------------------------------------------- | ------------------ |
| サムネイル               | api のコンテナの中（永続化しない）          | api                |
| 動画                     | 保存先（コンテナ内の `/download`）          | worker             |
| cookie                   | `cookies/<プロファイル名>.txt`              | browser・api・worker |
| 利用者が追加したサイト   | `cookies/profiles.json`                     | browser            |
| サイトの設定             | `settings/sites.json`                       | api                |
| yt-dlp 本体              | 名前付きボリューム `ytdlp-bin`              | dispatcher         |
| Redis のデータ           | 名前付きボリューム `redis-data`             | redis              |
| キュー・記録             | Redis（下表）                               | api・dispatcher・worker |
| 自動更新の記録           | `.git/ytdlp-updater/`                       | updater            |

Redis のデータは、名前付きボリュームに置く。公式のイメージは、版によって保存先をボリュームとして宣言せず、指定しないとコンテナの作り直しでキューと記録が消えるため。`docker compose down --volumes` では消える。

### Redis のキー

| キー                             | 型      | 内容                                                         |
| -------------------------------- | ------- | ------------------------------------------------------------ |
| `ytdlp:intakes:<id>`             | Hash    | 受け付けの記録。`probing`（解析中）か `failed`（解析の失敗）。解析に成功すると消える。失敗は 30 日で消える |
| `ytdlp:queue`                    | List    | 実行待ちのジョブ（JSON）                                     |
| `ytdlp:queue:dead`               | List    | 読めなかったジョブ                                           |
| `ytdlp:processing:<worker>`      | List    | 取り出した直後のジョブ                                       |
| `ytdlp:jobs:<状態>:<ジョブ id>`  | Hash    | ジョブの記録。状態が変わるとキーごと移る。30 日で消える      |
| `ytdlp:workers:<worker>`         | String  | worker が動いている印（リース）                              |
| `ytdlp:names:<ハッシュ>`         | String  | 保存するファイル名の予約                                     |
| `ytdlp:requests`                 | List    | `/schedule` の予約                                           |
| `ytdlp:requests:failed`          | List    | 実行に失敗した予約                                           |
| `ytdlp:events`                   | Pub/Sub | dispatcher への通知（`queued`・`check_update`）              |
| `ytdlp:updater`                  | Hash    | yt-dlp の確認・更新の結果                                    |
| `ytdlp:auth:profile:<名前>`      | Hash    | プロファイルの失効の印                                       |

記録の期限は `REDIS_TTL`（既定は 30 日）で、api と dispatcher に同じ値を渡す。worker は dispatcher の環境を引き継ぐ。

ジョブの記録の主な項目: `url`・`options`・`savedir`・`filename`・`output_name`（実際に使う名前）・`failed_count`・`error`・`error_code`（`login_required` / `interrupted`）・`login_url`・`worker_id`・`thumbnail`（元の画像の URL）。

## 安全面の前提

- web・api・redis-insight に認証は無い。LAN の中だけで使う前提で作っている（[公開範囲](manual/operation.md#公開範囲)）。外部からの利用者の確認は、Cloudflare Access と cloudflared に任せる（[外部から使う](manual/cloudflare.md)）。
- browser のポートは公開せず、web を通してだけ使えるようにする。
- dispatcher に Docker のソケットを直接渡さず、docker-proxy で操作の種類を絞る。ただし、コンテナを作る操作は許しているため、dispatcher が乗っ取られた場合にホストを守る仕組みではない。
- `updater` には、ビルドやネットワークの操作まで要るため、Docker のソケットを直接渡す。乗っ取られるとサーバ全体に及ぶので、既定では作らず、ポートも開かない。
- 利用者が指定できる yt-dlp のオプションは、許可リストに載せたものだけにする。コマンドの実行、パスの指定、サーバ内のファイルや認証情報の読み取りにつながるものは載せない。
  - 使えないものを並べる方式にしないのは、yt-dlp が自動で更新され、危険なオプションが後から増えても気づけないため。
  - モジュールで足すオプションにも、同じ一覧を使う。モジュールでは、ホスト名を変えられず、正規表現も書けない（処理が終わらない書き方で止められるのを防ぐため）。
  - `-` で始まる URL も、yt-dlp がオプションとして読むため拒否する。
  - api は受け付け時と予約の実行時に、worker は実行の直前に検査する。古い版で積まれたジョブも防ぐため。

## 主な設計の理由

| 決めたこと                                   | 理由                                                                               |
| -------------------------------------------- | ---------------------------------------------------------------------------------- |
| worker を常駐させず、1 件ごとに終了させる    | 使っていない間の負荷を無くす。毎回新しい状態で始まり、次の起動から新しい yt-dlp を使える |
| 解析を受け付け時に行う（`async` が無いとき） | ログインの要否や URL の誤りを、その場の応答で伝えられる                            |
| 画面からは解析を待たない                     | 大きなプレイリストの解析が、Tunnel の応答の時間の限り（約 2 分）を超えるため       |
| サイトの設定を Redis に置かない              | バックアップしやすいファイルに置くため。Redis のデータは `down --volumes` で消える。`cookies/` は秘密の置き場なので混ぜない    |
| yt-dlp を pip ではなく公式の実行ファイルで入れる | 動いているコンテナを作り直さずに、共有ボリュームの中身だけで更新できる             |
| browser だけ Debian を使う                   | Chromium が前提とする標準ライブラリ（glibc）が、他で使う Alpine には無い           |
| JavaScript の実行に Node.js を使う           | YouTube の解析に必要。yt-dlp の既定の deno は Alpine で動かなかった                |
