# Proposal

## Why

ytdlp Server は Docker と Linux を前提にしており、Windows PC だけでは使えない。Windows で常駐する 1 つのアプリとして動かし、Docker を用意しなくても LAN の端末から使えるようにする。

## What Changes

- Windows 用のアプリ（exe 一式）を設ける。操作画面・API・ダウンロードの実行・ログイン用ブラウザの操作を、1 つのアプリと 1 つのポートで提供する。Docker・Redis・nginx・Python の導入は要らない。
- サインインすると自動で起動し、通知領域（タスクバー右端）のアイコンから、画面を開く・設定・再起動・終了ができる。設定は専用の画面で行い、ファイルは Windows 標準の選択画面で選ぶ。動いている間は、LAN から開く URL と QR コードも出す。
- yt-dlp は同梱せず、利用者の操作なしに取得しない。`yt-dlp.exe` を、設定ファイルのパス、アプリのフォルダ、winget で入れた場所、PATH の順に探して使う。ffmpeg と deno も同じ扱いにする。
- yt-dlp・ffmpeg・deno とアプリ自身に新しい版が出たら、Windows の通知と設定画面で知らせる。確認は設定で止められる。
- yt-dlp・ffmpeg・deno は、設定画面から winget（Windows 標準のパッケージ管理）で、足りないものをまとめて入れられる。すでに置いてあるものは、winget 版に置き換えられる。winget で入れたものは、まとめてアンインストールできる。winget で入れたものは、ボタンで更新でき、設定すれば自動でも更新する。
- LAN 専用とする。LAN の外のアドレスからの接続と、LAN 用でないホスト名での要求を拒否する。
- 動画サイトへのログインは、PC に入っている Chrome か Edge を使い、今と同じ操作画面から行う。
- 自動の検査に Windows を加える。配布用の zip は CI で作り、PR でも作れることを検査する。main のタグでは、zip を付けた Release を自動で公開する。CI が出す exe には、組み込むソフトウェアそれぞれのライセンス文を入れる。

Docker 版の動作・API・設定は変えない。

### 含めないもの

- Cloudflare Tunnel、HTTPS、Windows サービスとしての動作
- YouTube 向けの証明用トークン（PO Token）の発行。これが必要な動画は、取得に失敗するか、選べる画質が減ることがある
- winget で入れていない yt-dlp・ffmpeg・deno と、アプリ自身の更新、exe へのデジタル署名
- Docker 版からの記録の引き継ぎ（cookie と設定のファイルは、手でコピーすれば使える）

## Capabilities

### New Capabilities

- `windows-host`: Windows での常駐、設定ファイル、記録の保存、配布物の動作
- `external-ytdlp`: 利用者が用意した yt-dlp などを使ってダウンロードを実行する動作
- `lan-access`: 入口で LAN の端末だけを通す動作
- `windows-login`: PC のブラウザを使って動画サイトにログインし、cookie を保存する動作

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- コード: `services/windows`（新規）。`services/api`・`services/worker`・`services/browser`・`services/common` は、Docker 版と共用できるように一部のファイル名と起動部分を分ける
- 依存: Windows 版だけに、通知領域の表示（pystray）、設定画面（Python 付属の Tkinter と Tcl/Tk、QR コードの segno）、exe の作成（PyInstaller）を加える
- テスト: 既存の単体テストを Windows でも動かす。`.github/workflows/ci.yml` に Windows の検査を足す
- 文書: `README.md`・`README_en.md`、`docs/architecture.md`、`docs/development.md`、`docs/manual/`（Windows 版の導入を新設）
