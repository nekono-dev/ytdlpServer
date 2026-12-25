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

Windows 版は `main.py` 以外を読み込む。Docker 版の起動コマンドは変わらない。先にこの整理だけを行い、既存のテストで動作が変わらないことを確かめる。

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
- PO Token の発行元が無いので、YouTube 向けの `mweb` の補完は行わない。yt-dlp の更新の確認も行わず、応答の文にも書かない。

### 6. worker はスレッドで動かす

`ThreadBackend` を `DockerBackend` と同じ形で作り、`run_once` をスレッドで呼ぶ。dispatcher のうち、終了の合図（signal）の登録と更新の確認は、Docker 版の起動部分へ移す。同時に 1 つしか動かないため、起動時に残っていた生存の印（リース）をすべて消し、途切れたジョブをすぐに再試行へ回す。

保存先を作れないなどの OS のエラーは、今は記録されずに worker が終わる。これを理由付きの失敗として記録する（Docker 版でも同じ改善になる）。

### 7. 名前の直し方

`common/file_names.py` に置き、Windows のときだけ、末尾の点と空白を除き、予約された名前（`CON`・`NUL`・`COM1` など）の前に `_` を付ける。フォルダを含む長さは、途中のファイルの印の分を空けて 259 文字に収まるように名前を縮める。点と空白だけの `savedir` は 400 にする。同じ名前の予約は、大文字と小文字を区別しない形で行う。

### 8. ログイン用ブラウザ

今の画面配信・入力・cookie の回収は、Chrome と Edge に共通の制御の仕組み（CDP）を使うため、そのまま使う。起動と停止だけを OS ごとに分ける。

- 探す順は、設定の `browser`、Chrome、Edge。Edge は新しい利用者データでも Windows のアカウントで自動的にサインインすることがあり、端末の種類の偽装も Chrome の方が食い違いが少ないため、Chrome を先にする。
- `Xvfb`・`--no-sandbox`・描画の指定は使わない。隠れた窓やロック中でも描画を続ける指定を加える。
- 制御用のポートは `--remote-debugging-port=0` で空いている番号を選ばせ、ブラウザが利用者データに書く `DevToolsActivePort` から読む。PC の中（127.0.0.1）だけで待ち受ける。
- 窓は PC の画面にも出る。画面の無い動かし方（ヘッドレス）は、サイトの人の確認で弾かれるため使わない。窓が出ることは手順書に書く。
- 停止はジョブオブジェクトで行う。利用者データは専用の一時フォルダに置き、起動時にも残りを消す。

### 9. ファイルの置き場と設定

`%LOCALAPPDATA%\ytdlpServer\` に、`config.toml`・`data.db`・`cookies\`・`settings\`・`logs\` を置く。このフォルダは既定で本人と管理者だけが読める。Docker 版の cookie の権限指定（0600）は Windows では働かないため、これで代える。

```toml
yt_dlp = 'C:\Tools\yt-dlp.exe'      # 必須
download_dir = 'D:\Videos'          # 必須
ffmpeg = ''                         # 空なら PATH から探す
deno = ''                           # 空なら PATH から探す
browser = ''                        # 空なら Chrome、Edge の順に探す
port = 8080
max_downloads = 1
retry_count = 5
allowed_hosts = []                  # 追加で許す PC の呼び名
```

- パスは、`\` をそのまま書ける一重引用符で示す。BOM（ファイルの先頭に付く印）付きの UTF-8 も読む。パスは絶対パスに限る。
- 設定を環境変数に変えてから、今のモジュールを読み込む。設定の反映は、プロセスを起動し直して行う。
- ファイルの置き換えは、Windows では相手が開いていると失敗するため、短い間だけ繰り返す。
- ログは 5 MB × 5 ファイルまで。

### 10. 常駐と配布

- 通知領域は pystray を使う。自動起動は `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` に登録し、管理者権限を使わない。初回に有効にしたことを記録し、以後は利用者の選択を優先する。exe の場所が変わったら、有効な場合だけ登録を直す。
- 二重起動は、名前付きミューテックス（Windows 全体で 1 つだけ持てる印）で防ぐ。
- PyInstaller のフォルダ形式で作り、zip にする。1 つの exe にまとめる形式は、起動のたびに展開が入り、誤検知も受けやすい。
- GitHub Actions の Windows 環境で、テスト、exe の作成、偽の `yt-dlp.exe` を使った起動の確認、zip の中身の検査を行う。`v*` のタグでは、zip を付けた Release の下書きを作る。公開は人が行う。
- 同梱する部品のライセンスの一覧を zip に入れる（pystray は LGPL）。

## Risks / Trade-offs

- [ロック中や画面が消えた PC で、ブラウザが画面を送らない可能性がある] → 最初の作業として実機で確かめる。動かなければ先へ進まず、仕様の見直しを利用者に相談する。
- [サイトの人の確認で、Windows のブラウザが弾かれる可能性がある] → 同じ段階で確かめる。逃げ道として、cookie ファイルを置く方法を用意する。
- [`LocalStore` と Redis の動作のずれ] → 両方に同じテストを実行する。
- [ファイル名の整理で Docker 版を壊す] → 単独のコミットにし、既存の単体テストとコンテナの起動の検査を通す。
- [署名が無く、SmartScreen やウイルス対策ソフトの警告が出る] → 手順書で説明する。署名は今回の範囲に含めない。
- [Windows のファイアウォールの許可を断ると、LAN からつながらない] → 手順書に、プライベートネットワークだけを許可する方法を書く。許可には管理者権限が要る。
- [CGNAT や VPN（100.64.0.0/10 など）の端末は使えない] → LAN 専用の範囲とする。
- [PO Token が無く、取得できない YouTube 動画がある] → 手順書と困ったときの文書に書く。
