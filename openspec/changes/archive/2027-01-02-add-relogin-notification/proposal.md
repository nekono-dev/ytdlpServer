# Proposal

## Why

ログインが必要なサイトでは、保存した cookie が古くなると、ダウンロードが
「ログインが必要です」で止まって初めて気づく。切れる前に知らせることができれば、
失敗を待たずにログインし直せる。

現行の失敗通知には、どのサイトのログインかも示されない。

## What Changes

- サイトごとに、セッションの期限を推定して、指定した日数前・時刻に 1 度だけ
  「前回のログインから時間が経っています。セッションを更新してください」と通知する。
  期限の推定は、期限が最も遅い cookie の期限と、前回のログインがもった日数
  （適応型）の両方を見て、早いほうを使う。実績も期限も無い初回は、ログインから
  30 日を期限とみなす。
- 通知は繰り返さない。1 度知らせたら、サイトの一覧とサイトの設定に
  「再ログインが必要」と表示するだけにする。ログインし直すと表示は消え、
  次回分が数え直される。先送りは実装しない。
- 通知の切り替えは「完了したとき」「失敗したとき」と独立させる。
  通知タブでサイトごとに、オン・オフと、何日前（1〜7 日）・何時に知らせるかを
  設定できる。利用者が追加したサイトにも対応する。
- ログインが必要で失敗した通知にサイト名を入れ、通知と履歴を押すと
  そのサイトの設定（「ログインし直す」がある画面）を開く。
  同じログインについての失敗通知は 1 度だけにする。

## Capabilities

### New Capabilities

なし

### Modified Capabilities

- `push-notification`: セッション更新の事前通知、サイトごとの設定、
  ログイン失敗通知のサイト名・導線・重複抑制を加える。

## Impact

- コード: `services/common/cookies.py`（ログイン日時・期限・適応型の記録）、
  `services/common/push_events.py`（開く先とサイト名）、
  `services/api/src/relogin.py`（新規。判定と設定）、`services/api/src/push.py`、
  `services/api/src/api_app.py`、`services/api/src/intakes.py`、
  `services/browser/src/session.py`（ログイン保存時の記録）、
  `services/worker/src/worker_run.py`、`services/web/src/`（通知タブ・サイト表示・sw.js）
- テスト: `tests/test_relogin.py`（新規）、`tests/test_cookies.py`、`tests/test_push.py`、
  e2e
- 文書: `docs/manual/webui.md`・`webui_en.md`・`api.md`
- Docker 版と Windows 版の両方で成立する（判定と送信は api 側）。
