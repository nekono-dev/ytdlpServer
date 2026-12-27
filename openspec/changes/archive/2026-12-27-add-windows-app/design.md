# Design

## Context

動機と範囲は [proposal.md](proposal.md) を参照。今のコードで、Windows へ移すときに効いてくる点は次のとおり。

- api・worker・browser は別々のコンテナで動く前提で、`main.py` と `function.py` という同じ名前のファイルを持つ。`main.py` は読み込んだ時点で Redis へつなぎ、失敗すると終了する。
- Redis は、キュー・記録・期限・通知に使う。使っている操作は約 20 種類で、`jobs.py`・`intakes.py`・`job_status.py` に散らばっている。Redis には公式の Windows 版が無い。
- worker の起動は `backends.py` の `DockerBackend` に分けてあり、差し替えられる。worker は 1 件ごとに `run_once` を実行する。
- 接続元の確認（`Origin`）・画面の配信・中継は nginx の設定にある。
- ログイン用ブラウザは `Xvfb`（仮の画面）、`os.killpg`、固定の 9222 番に依存する。
- yt-dlp の共通設定は `/etc/yt-dlp.conf` にある。

## Goals / Non-Goals

**Goals:**

- 検査・キュー・再試行・状況の一覧・画面のコードを 2 重に持たず、Docker 版と共用する。
- Docker 版の動作とデータの形を変えない。

**Non-Goals:**

- Docker 版の Redis を置き換えること
- Windows 以外の OS の単独アプリ
- PC のスリープを止めること（スリープ中は動かない。電源の設定は手順書で案内する）

## Decisions

### 1. 1 つのプロセスにまとめる

通知領域の表示（主スレッド）、入口の Web サーバ（aiohttp。1 スレッド）、ダウンロードの実行（スレッド）を 1 つのプロセスで動かす。

- 理由: 起動・停止・異常終了の扱いが 1 か所で済む。重い処理は yt-dlp の子プロセスで行うため、分ける利点が小さい。
- 見送った案: api・worker・browser を別々の exe にする案は、管理と配布が複雑になる。Docker Desktop や WSL を使う案は、導入の手間が残り、常駐アプリにならない。

### 2. 重なるファイル名を改め、起動部分を分ける

| 今 | 変更後 |
| --- | --- |
| `api/src/main.py` | `api_app.py`（API の本体）と、起動だけの `main.py` |
| `api/src/function.py` | `probe.py` |
| `worker/src/main.py` | `worker_run.py`（1 件の実行）と、起動だけの `main.py` |
| `worker/src/function.py` | `download.py` |
| `browser/src/main.py` | `login_app.py` と、起動だけの `main.py` |

dispatcher は `dispatch.py`（本体）と、起動だけの `dispatcher.py` に分ける。

Windows 版は起動だけのファイル以外を読み込む。Docker 版の起動コマンドは変わらない。先にこの整理だけを行い、既存のテストで動作が変わらないことを確かめる。

### 3. 記録の保存先を差し替えられるようにする

`common/store.py` の `connect(url)` が、`redis://` なら今の Redis、`sqlite:` なら `LocalStore` を返す。`LocalStore` は、このコードが使う操作だけを Redis と同じ意味で SQLite に実装する。

- 1 本のロックで直列にし、まとめて行う操作（`pipeline`）は 1 つのトランザクションにする。期限（TTL）は時刻で持ち、読むときと定期的な掃除で消す。
- 通知（`publish`・`pubsub`）はプロセス内だけで行う。
- `renamenx` の対象が無いときは、今のコードが受け止めている redis の例外を出す。そのため redis の Python 部品は同梱する（サーバではない）。
- 同じテストを、本物の Redis と `LocalStore` の両方に対して実行し、意味のずれを防ぐ。
- 見送った案: Redis 互換の Windows 版（Memurai など）の同梱は、配布の条件と常駐プロセスが増える。保存の層を作り直す案は、Docker 版への影響が大きい。

### 4. 入口は aiohttp で受け、API はプロセスの中で直接呼ぶ

1 つのポートで、接続元・`Host`・`Origin` の確認、画面のファイルの配信、ログインの操作（`/login/` の下に `login_app` を置く）を行う。API（Flask）へは、受けた要求を専用のスレッドの集まりで直接渡す。

- 理由: API を別のポートで待ち受けて中継すると、PC 内のそのポートが入口の確認を通らない経路になる。
- 応答のヘッダと `Origin` の判定は、nginx の設定と同じ結果になることをテストで確かめる。
- 待ち受けは IPv4 だけにする。IPv6 は LAN の端末も公開アドレスを使うことがあり、LAN かどうかをアドレスで判断できないため。
- `Host` の確認は Docker 版に無い。DNS の向き先のすり替えは `Origin` の確認では防げないため、LAN 専用の Windows 版に加える。
- 接続元には実際の通信相手だけを使い、`X-Forwarded-For` は見ない。

### 5. yt-dlp の起動を 1 か所にまとめる

`common/ytdlp_process.py` に、コマンドの先頭部分と、子プロセスの開始・停止を置き、解析とダウンロードの両方が使う。Docker 版は今と同じ `yt-dlp` を起動する。Windows 版では次のようにする。

- 先頭に `<設定のパス> --ignore-config --encoding utf-8` を置き、設定があれば `--ffmpeg-location` と `--js-runtimes deno:<パス>` を付ける。出力は UTF-8 として読み、読めない文字は置き換える。
- 窓を出さない指定（`CREATE_NO_WINDOW`）で起動する。
- 子プロセスを Windows のジョブオブジェクト（まとめて止められるプロセスの組）に入れる。`yt-dlp.exe` は自分の子を起動するため、親だけを止めると残る。アプリが異常終了しても、組ごと止まる。止め方は強制終了とし、途中のファイルから再開する。
- 本アプリも PyInstaller で作るため、子に渡す環境から PyInstaller の状態を除く（`PYINSTALLER_RESET_ENVIRONMENT=1`、DLL の検索先を元に戻す）。残すと、同じ PyInstaller 製の `yt-dlp.exe` が誤動作しうる。
- PO Token の発行元が無いので、YouTube 向けの `mweb` の補完は行わない。Docker 版のような yt-dlp の自動更新も行わず、応答の文にも書かない（新しい版の知らせは決定 13）。

### 6. worker はスレッドで動かす

`ThreadBackend` を `DockerBackend` と同じ形で作り、`run_once` をスレッドで呼ぶ。dispatcher のうち、終了の合図（signal）の登録と更新の確認は、Docker 版の起動部分へ移す。同時に 1 つしか動かないため、起動時に残っていた生存の印（リース）をすべて消し、途切れたジョブをすぐに再試行へ回す。

保存先を作れないなどの OS のエラーは、今は記録されずに worker が終わる。これを理由付きの失敗として記録する（Docker 版でも同じ改善になる）。

### 7. 名前の直し方

`common/file_names.py` に置き、Windows のときだけ、末尾の点と空白を除き、予約された名前（`CON`・`NUL`・`COM1` など）の前に `_` を付ける。フォルダを含む長さは、途中のファイルの印の分を空けて 259 文字に収まるように名前を縮める。点と空白だけの `savedir` は 400 にする。同じ名前の予約は、大文字と小文字を区別しない形で行う。

### 8. ログイン用ブラウザ

今の画面配信・入力・cookie の回収は、Chrome と Edge に共通の制御の仕組み（CDP）を使うため、そのまま使う。起動と停止だけを OS ごとに分ける。

- 探す順は、設定の `browser`、Chrome、Edge。Edge は新しい利用者データでも Windows のアカウントで自動的にサインインすることがあるため、Chrome を先にする。
- スマートフォンから使うときも、PC のブラウザのまま動かす（User-Agent の変更、タッチ端末のふり、スマートフォン用の表示の指定をしない）。Docker 版のようにスマートフォンを名乗ると、利用者の PC の Edge で、ニコニコと YouTube のログインを断られたため。表示の幅だけを端末に合わせる。指の操作も、タップはマウスのクリック、動かす操作はホイールに直して送る。タッチのまま送ると、ニコニコの Cloudflare の確認を押せなかったため。2 本の指での拡大と、つまんで動かす操作（スライダーなど）はできない。
- `Xvfb`・`--no-sandbox`・描画の指定は使わない。隠れた窓やロック中でも描画を続ける指定を加える。
- 制御用のポートは、アプリが空いている番号を選んで渡し、PC の中（127.0.0.1）だけで待ち受ける。番号をブラウザに選ばせる指定（`--remote-debugging-port=0`）は使わない。自動操作の印とみなされて `navigator.webdriver` が `true` になり、Docker 版（9222 番に固定）では通るログインを、サイトに断られるため。
- 窓は PC の画面にも出る。画面の無い動かし方（ヘッドレス）は、サイトの人の確認で弾かれるため使わない。窓が出ることは手順書に書く。
- 停止はジョブオブジェクトで行う。利用者データは専用の一時フォルダに置き、起動時にも残りを消す。

### 9. ファイルの置き場と設定

`config.toml` と既定の保存先 `download\` は、利用者が見つけやすいよう、exe と同じフォルダに置く。`data.db`・`cookies\`・`settings\`・`logs\` は `%LOCALAPPDATA%\ytdlpServer\` に置く。こちらのフォルダは既定で本人と管理者だけが読める。Docker 版の cookie の権限指定（0600）は Windows では働かないため、これで代える。

```toml
yt_dlp = 'C:\Tools\yt-dlp.exe'      # 空なら exe と同じフォルダ、winget、PATH の順に探す
ffmpeg = ''                         # 同上
deno = ''                           # 同上
download_dir = 'D:\Videos'          # 空なら exe と同じ場所の download フォルダ
browser = ''                        # 空なら Chrome、Edge の順に探す
port = 8080
max_downloads = 1
retry_count = 5
allowed_hosts = []                  # 追加で許す PC の呼び名
check_updates = true                # 新しい版が出たら知らせる
auto_update = false                 # winget で入れたものを自動で更新する
```

- パスは、`\` をそのまま書ける一重引用符で示す。BOM（ファイルの先頭に付く印）付きの UTF-8 も読む。パスは絶対パスに限る。
- 設定画面は Tkinter で作る。Windows 標準の部品とファイル選択画面が使え、別の部品を足さずに済む。通知領域の部品と混ざらないよう、同じ exe を `--settings` で別のプロセスとして起動する。保存したら、動いているアプリへ再起動の合図を送る。
- 設定画面は、yt-dlp・ffmpeg・deno のどれかが見つからないときと、設定に誤りがあるときに、起動時に開く。無いまま使うと決めたものはデータのフォルダに覚え、それだけなら開かない。
- 設定画面の「基本」に、LAN から開く URL と QR コードを出す。動いているかは、常駐側が動作中だけ置く `port` ファイルを読み、そのポートにつながるかで確かめる（異常終了で残ったファイルを信じない）。IP アドレスは、外へ向かうときに使われるものを優先する。仮想マシン用などのアドレスを選ぶと、スマートフォンから開けないため。QR コードは segno（BSD ライセンス、Python だけで書かれ、ほかの部品が要らない）で作る。
- 保存では、変わった項目の行だけを書き換える。書き方の誤りなどで書き換えられないときは、元のファイルを `config.toml.bak` に残して、ひな形から作り直す。
- exe のフォルダを丸ごと消すと、設定と既定の保存先の動画も消える。更新の手順では、アプリのものだけを消すように書く。
- 設定を環境変数に変えてから、今のモジュールを読み込む。設定の反映は、プロセスを起動し直して行う。
- ファイルの置き換えは、Windows では相手が開いていると失敗するため、短い間だけ繰り返す。
- ログは 5 MB × 5 ファイルまで。

### 10. 常駐と配布

- 通知領域は pystray を使う。自動起動は `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` に登録し、管理者権限を使わない。初回に有効にしたことを記録し、以後は利用者の選択を優先する。exe の場所が変わったら、有効な場合だけ登録を直す。
- 二重起動は、名前付きミューテックス（Windows 全体で 1 つだけ持てる印）で防ぐ。
- PyInstaller のフォルダ形式で作り、zip にする。1 つの exe にまとめる形式は、起動のたびに展開が入り、誤検知も受けやすい。
- zip の直下に exe を置き、中に同じ名前のフォルダを作らない。Windows の「すべて展開」は zip の名前のフォルダを作るため、二重になる。
- exe の作成と zip へのまとめ（パッケージング）は、GitHub Actions の Windows 環境で行う。手元で作った exe や zip は配布しない。

### 11. CI での作成と公開

`.github/workflows/ci.yml` に、次の 2 つのまとまり（job）を加える。

| job | 動く場面 | 行うこと |
| --- | --- | --- |
| パッケージング | pull_request、main への push、`v*` のタグ、手動の実行 | exe の作成、偽の `yt-dlp.exe` を使った起動の確認、zip の作成、中身とライセンス文の検査、zip を実行の成果物（Actions の画面から取れるファイル）として保存 |
| Release | `v*` のタグだけ | タグの位置の確認、パッケージングで作った zip を付けた Release の公開 |

- PR では、パッケージングの job が失敗すれば検査の失敗になる。Release は作らない。
- Release の job は、他のすべての job が成功してから動く。zip は作り直さず、同じ実行で検査したものを使う。
- 「main のタグ」は、タグの指すコミットが main の本線（`git rev-list --first-parent origin/main`。取り込まれた側の枝のコミットは含まない）にあることとする。GitHub Actions のタグの条件はコミットの位置を見ないため、履歴をすべて取得して job の中で確かめ、無ければ Release を作らずに失敗にする。判定はスクリプトに分けて単体テストする。
- 書き込みの権限（`contents: write`）は Release の job だけに付け、他は今の `contents: read` のままにする。
- タグ付けをリリースの操作とみなし、人の操作を待たずに公開する。zip の無い Release が見えないよう、下書きを作って zip を付け終えてから公開に切り替える。途中で失敗したら下書きのまま残し、公開しない。
- タグを付けるとすぐ誰でも取れるようになるため、実機での確認（作業 8）はタグの前に、手動の実行で作った zip で済ませる。
- `v*` は Docker 版と共通のため、Docker 版だけの変更でも、その版の Windows 版の zip が公開される。

### 12. ライセンス文の同梱

CI が出すすべての exe を対象とし、配布用の zip だけでなく、作業 1.1 の確認用の exe も同じ仕組みで zip にまとめて検査する。

zip の `licenses/` に、組み込むソフトウェアごとのフォルダを作り、配布元の著作権表示・ライセンス本文・NOTICE をそのまま入れる。名前・版・ライセンスの種類・入手先をまとめた目次（`THIRD-PARTY-NOTICES.md`）と、本アプリの `LICENSE` も入れる。

対象は次のとおり（2026-12-26 に、配布元の Windows 版の部品を調べた時点。版と顔ぶれは作成時に変わりうる）。

| 対象 | 含まれるもの | ライセンス文の出どころ |
| --- | --- | --- |
| Python 本体 | `python312.dll`、標準の部品（`.py`・`.pyd`） | Python の `LICENSE.txt`（PSF。Windows 版の追加条件を含む） |
| Python に付く DLL と組み込みの部品 | OpenSSL、libffi、SQLite、bzip2、liblzma（XZ）、zlib、expat、libmpdec、HACL*、BLAKE2、Unicode のデータ、Tcl/Tk | `LICENSE.txt` に無いもの（zlib・expat・libmpdec・XZ の表記は見当たらない。OpenSSL は Apache 2.0 の本文はあるが名前の表記が無い）は、各配布元の本文を `services/windows/licenses/` に置く |
| Microsoft の実行時部品 | `vcruntime140.dll`・`vcruntime140_1.dll` など | `LICENSE.txt` の「Additional Conditions」。再配布の条件を含む |
| PyInstaller | 起動部分（bootloader）と、実行時の差し込み処理 | PyInstaller の `COPYING.txt`（GPL と起動部分の例外、差し込み処理は Apache 2.0） |
| Python の追加部品（直接使うもの） | Flask、redis、aiohttp、tldextract、Pillow、pystray | 各部品の配布物にあるライセンスのファイル |
| 上の部品が使う部品 | Werkzeug、Jinja2、MarkupSafe、itsdangerous、blinker、click、colorama、six、yarl、multidict、frozenlist、propcache、aiosignal、aiohappyeyeballs、attrs、typing_extensions、requests、urllib3、idna、charset-normalizer、certifi、requests-file、filelock など | 同上 |
| 部品の中に含まれる別のソフトウェア・データ | Pillow の libjpeg-turbo・libwebp・libtiff・OpenJPEG などの画像用ライブラリ、aiohttp の llhttp、tldextract の Public Suffix List（MPL 2.0） | Pillow と aiohttp は部品のライセンスのファイルに含まれる。Public Suffix List は含まれないため本文を置く |

操作画面（`services/web/src`）には、外部のライブラリやフォントは入っていない。

- 組み込む対象は、依存の宣言ではなく出来上がりから決める。PyInstaller が記録する一覧（exe の中にまとめた部品と、フォルダに置いたファイル）の全項目を、部品ごとの対応表に割り当てる。割り当ての無いファイル、ライセンス文の無い部品があれば、検査を失敗にする。依存の更新で部品が増えても、PR の段階で気付ける。
- Windows 版の依存は `services/windows` の一覧に分ける。`services/api`・`services/worker` の一覧にある `bgutil-ytdlp-pot-provider` は yt-dlp の追加部品なので、Windows 版に入れない。
- 設定画面が使う Tcl/Tk は、それぞれの本文を入れる。Tcl に含まれる LibTomMath の本文も入れる。確認用の exe では使わないので除く。
- Python に内蔵されたものは、Python の部品表（`Misc/sbom.spdx.json`）とも照らし合わせる。Python の文書に表示の無い HACL*（MIT）・BLAKE2（CC0）と、Unicode のデータの本文を置く。
- Pillow の AVIF・文字描画・色変換の部品は組み込まない。中に含まれる libaom や raqm などの表示が、配布元のライセンス文に足りないため。使わないと決めたものは対応表に書き、組み込まれたら検査を失敗にする。AVIF のサムネイルだけは、Windows 版では出ない。
- libjpeg-turbo のライセンスが求める一文（Independent JPEG Group の成果に基づくこと）を、目次に書く。
- pystray（LGPL）は、利用者が差し替えられるように、exe の中にまとめず `.py` のままフォルダに置き、GPL と LGPL の本文を両方入れる。目次には、pystray を使っていることと LGPL が適用されることを明記する。本アプリの利用条件で、改変や、そのための解析を禁じない。
- MPL 2.0 の certifi と Public Suffix List は、本文に加えて、使った版のソースの入手先を目次に必ず書く。無ければ検査を失敗にする。
- Microsoft の実行時部品は、再配布の条件（部品の表示を変えない、Windows 以外で動かすために配らない、など）を利用条件の文書（`licenses/` の中）として zip に入れ、手順書からも示す。この条件は Microsoft の部品だけに掛かり、本アプリの 0BSD は変えないことも書く。`ucrtbase.dll` と `api-ms-win-*.dll` は、Windows 10 以降が自分で持つため同梱しない。
- 短い告知だけで本文の無い部品（requests-file など）には本文を補う。Apache・MPL・GPL は、本文にしか無い文があることを検査する。

### 13. 新しい版の確認

今の版は各コマンドから、最新の版は配布元から取り、アプリが比べる。

| 対象 | 今の版 | 最新の版 |
| --- | --- | --- |
| yt-dlp・deno | `--version` | GitHub の `releases/latest` の転送先のタグ（Docker 版の `updater.latest_tag` を使う） |
| ffmpeg | `-version` の 1 行目 | `https://www.gyan.dev/ffmpeg/builds/release-version` |
| アプリ自身 | exe に組み込んだ `version.txt`（作成時のタグ） | yt-dlp と同じ方法 |

- コマンドに確認を任せない。yt-dlp は確認だけができず（`-U` はその場で入れ替える）、ffmpeg には機能が無く、deno の `upgrade --dry-run` は配布ファイルまで取得するため。GitHub の API は回数の制限があるので使わない。deno の `dl.deno.land` は、Python からの要求を 403 で断るので使わない。
- 比べるのは、番号だけの正式な版どうしに限る。ffmpeg の開発版など、番号が分からないものは「確認できません」と示し、通知しない。タグから作っていない exe は、アプリ自身を確認しない。
- 常駐側が、起動の 1 分後と、その後は 1 日 1 回、確認する。取れなかったものは 1 時間後に取り直す。結果と、知らせた版はデータの `updates.json` に残し、同じ版は 1 回だけ通知する。失敗してもログに書くだけで、ほかの動作に影響させない。
- 設定画面は `updates.json` を読み、選んでいる exe の版と比べて示す。版を調べる間も画面を止めないよう、別のスレッドで行う。
- winget で入れたものは、最新の版も winget に聞く（`winget show --versions`）。配布元で公開されてから winget に載るまで、数時間から 1 日ほど遅れるため。

### 14. winget での導入・置き換え・更新・アンインストール

winget を基本とし、場所の指定は winget を使わない人の設定として「詳細設定」に置く。ボタンは行ごとではなく、種類ごとに 1 つにする。

| あるもの | 出すボタン | 行うこと |
| --- | --- | --- |
| 見つからないもの | winget でインストール（一部だけなら「不足分を winget でインストール」） | 見つからないものに `winget install` |
| winget 以外で入れたもの | winget版に変更 | `winget install` の後、今のファイルを消し、設定のパスを空にする |
| winget で入れたもので、新しい版があるもの | winget で更新 | `winget upgrade`（ffmpeg は `winget install` を重ねる） |
| winget で入れたもの | winget版をアンインストール | `winget uninstall` |

- 確認は 1 回だけ出し、中では 1 つずつ順に行う。winget はまとめて指定することもできるが、アンインストールは 1 つでも認識されないと何も消えない。1 つずつなら、行ごとに進み具合を示せ、失敗しても残りを続けられる。すべて終わるまで yt-dlp の起動を待たせ、途中でほかのダウンロードが割り込んで残りが断られることを防ぐ。
- アンインストールは、`--id` では ffmpeg が認識されないため、winget が付けた登録名（置き場のフォルダの名前。`--product-code`）で指定する。画面に示しているものだけを対象にする。
- 使うのは `yt-dlp.yt-dlp`・`Gyan.FFmpeg.Essentials`・`DenoLand.Deno`。`yt-dlp.yt-dlp` は、版によって deno と別の ffmpeg（番号の無い開発版）を一緒に入れるので、`--skip-dependencies` で省き、1 つずつ入れる。手で入れた `Gyan.FFmpeg`・`yt-dlp.FFmpeg` も、winget のものとして扱う。
- winget で入れたものは、PATH ではなく winget の置き場（`%LOCALAPPDATA%\Microsoft\WinGet\Packages`、`%ProgramFiles%\WinGet\Packages`）から直接探す。動いているプロセスには、変わった PATH が届かないため。置き場の中の exe かどうかで、winget のものかを見分ける。
- `Gyan.FFmpeg.Essentials` と `Gyan.FFmpeg` は、winget で入れた直後でも `winget upgrade` が「入っていない」と答える（winget 1.11 で確認）。その答えのときは `winget install` を重ねる。新しい版に入れ替わり、古い版は残らない。
- `yt-dlp.exe -U` は使わない。winget で入れたものを `-U` で入れ替えると、winget は「変更されている」として次の更新を断る。利用者が `-U` を使っていた場合だけ、`--force` を付けてやり直す（取得したファイルの検証は省かれない）。
- 置き換えで消すのは、使っている exe（ffmpeg は、同じフォルダの `ffprobe.exe` も）だけ。先に画面で場所を示して確かめ、winget のものが使えると分かってから消す。導入に失敗したら、何も消さない。
- 導入の前に、winget と各ソフトウェアの利用条件に同意することになると画面で示す。
- yt-dlp は動いている間も自分の exe から部品を読み、ffmpeg と deno は yt-dlp が起動する。そのため、どれを入れ替えるときも、消すときも yt-dlp が動いていないことを確かめ（exe を書き込み用に開けるかで分かる。実行中は Windows が断る）、入れ替えの間は、名前付きミューテックスで yt-dlp の起動を待たせる。
- 入れ替えで exe の場所が変わる（ffmpeg は、フォルダの名前に版が入る）。常駐側は、yt-dlp を起動する直前に、場所が無くなっていれば探し直す。アプリの再起動は要らない。
- 自動更新（`auto_update`）は、初期値を切とする。決定 13 の確認で新しい版が見つかり、yt-dlp が動いていないときに行う。動いていれば 10 分後に見直す。失敗したら通知に切り替え、次は 1 日後に試す。管理者の権限が要るもの（`%ProgramFiles%` に入れたもの）は、許可を求める画面が突然出ないよう、自動では更新しない。
- 途中で画面やアプリを閉じても、終わるのを待ってからプロセスを終える。
- winget が無い PC では、ボタンを出さず、「詳細設定」での指定を案内する。入手先と必要なファイルは手順書に書く。

## Risks / Trade-offs

- [winget の配布物が変わり、更新で動かなくなる] → 自動更新は初期値を切にし、更新したことを版と一緒に通知する。
- [置き換えで、利用者が使い続けたいファイルを消す] → 消すファイルの場所を示して確かめる。
- [配布元が版の示し方や URL を変えると、確認できなくなる] → 番号の形でなければ捨て、ログに残す。知らせが出ないだけで、ほかの動作は変わらない。
- [ライセンス文の手で置いた分が、版の更新で古くなる] → 対応表に版を書き、出来上がりの版と違えば検査を失敗にする。
- [Microsoft の実行時部品の再配布には、利用者側にも条件を課すことが求められる] → 利用条件の文書を zip に入れ、手順書でも示す。解釈が分かれうるため、確実にしたい場合は専門家に確認する。
- [ロック中や画面が消えた PC で、ブラウザが画面を送らない可能性がある] → 最初の作業として実機で確かめる。動かなければ先へ進まず、仕様の見直しを利用者に相談する。
- [サイトの人の確認で、Windows のブラウザが弾かれる可能性がある] → 同じ段階で確かめる。逃げ道として、cookie ファイルを置く方法を用意する。
- [`LocalStore` と Redis の動作のずれ] → 両方に同じテストを実行する。
- [ファイル名の整理で Docker 版を壊す] → 単独のコミットにし、既存の単体テストとコンテナの起動の検査を通す。
- [署名が無く、SmartScreen やウイルス対策ソフトの警告が出る] → 手順書で説明する。署名は今回の範囲に含めない。
- [Windows のファイアウォールの許可を断ると、LAN からつながらない] → 手順書に、プライベートネットワークだけを許可する方法を書く。許可には管理者権限が要る。
- [CGNAT や VPN（100.64.0.0/10 など）の端末は使えない] → LAN 専用の範囲とする。
- [PO Token が無く、取得できない YouTube 動画がある] → 手順書と困ったときの文書に書く。
