# Proposal

## Why

Windows 版は、yt-dlp・ffmpeg・deno の新しい版も配布元（GitHub と gyan.dev）に問い合わせて通知している。これらは winget（Windows 標準の、アプリを入れるための仕組み）で入れて更新できるようになったため、配布元への確認は要らない。知らせる必要があるのは、winget では更新できない ytdlp Server 本体である。

また、設定画面のタブ（「基本」「詳細設定」の切り替えボタン）が小さく、押しにくい。

## What Changes

- 新しい版の通知は、ytdlp Server 本体だけにする。1 日 1 回 GitHub の Release を確かめ、新しい版があれば Windows の通知で 1 回知らせる。
- yt-dlp・ffmpeg・deno について、GitHub と gyan.dev への問い合わせと、新しい版の通知をやめる。
- winget で入れたものは、winget にだけ最新の版を確かめる。設定画面の「新しい版 ○○ があります」の表示、「winget で更新」、自動更新、更新し終えたことの通知は残す。
- winget 以外で入れたものは、設定画面に今の版だけを示す。
- 設定画面のチェックの文を「ytdlp Server の新しい版が出たら知らせる（1 日 1 回、GitHub に問い合わせる）」に変える。設定の名前 `check_updates` は変えない。
- 設定画面のタブを大きくする。

## Capabilities

### New Capabilities

なし

### Modified Capabilities

- `windows-host`: 「新しい版の通知」の対象を本体だけにし、「winget で入れたものの更新」に、最新の版の確かめ方を加え、「設定画面」にタブの大きさを加える。元の仕様は、まだ整理（archive）していない変更 `add-windows-app` にある

## Impact

- コード: `services/windows/src/` の `update_check.py`・`settings_window.py`・`ytdlp_server.py`・`app_config.py`（設定ファイルのひな形の説明）
- テスト: `tests/test_update_check.py`・`test_settings_window.py`・`test_windows_app.py`
- 文書: `docs/manual/windows.md`・`docs/architecture.md`
- Docker 版と API は変わらない。設定ファイルはそのまま使える。
