# Proposal

## Why

操作画面はホーム画面に追加できるが、専用のアイコンが無く、アプリとしてインストールする情報も持たない。また、状況の一覧に残った記録は 7 日たつまで消せず、不要なものや、もう再試行しない失敗が残り続ける。

## What Changes

- 操作画面を PWA（ブラウザからアプリのようにインストールできる Web ページ）にする。名前・アイコン・表示の仕方を定めたファイルを配り、iPhone・Android・PC で、アドレス欄の無い画面として開けるようにする。
- アイコンを新しく作る。5 案（`icons/`）から利用者が選んだ 1 つを使う。ブラウザのタブにも同じものを出す。
- アプリとして開くと再読み込みのボタンが無いため、Cloudflare Access の認証の期限が切れたときに、画面から読み込み直せるようにする。
- 完了・失敗の記録を 1 件ずつ消す API（`DELETE /jobs/<id>`）を足す。保存した動画は消さない。
- 状況の一覧で、行を左へスワイプすると記録を消す。直後なら「取り消す」で戻せる。マウスやキーボードでも消せるボタンを設ける。

作らないもの:

- 電波が無いときの表示、画面のファイルの端末への保存、通知
- ほかのアプリの「共有」から URL を受け取る機能
- 待機中・実行中のダウンロードの中止
- まとめて消す操作

## Capabilities

### New Capabilities

- `installable-app`: 操作画面を端末にインストールし、アプリとして開いて使う動作
- `download-history`: 終わったダウンロードの記録を、API と画面から消す動作

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- 画面: `services/web/src`（`index.html`・`app.js`・`api.js`・`gesture.js`・`style.css`・`en.js`、manifest とアイコンの追加）
- API: `services/api/src/main.py`・`job_status.py`・`intakes.py`。既存の API の動作は変えない
- テスト: `tests/test_api_web.py`、`tests/e2e/web-app.spec.ts`、`tests/e2e/fake_web.py`
- 文書: `docs/manual/webui.md`・`webui_en.md`・`api.md`、`docs/architecture.md`、`docs/development.md`
- 既存の利用者: すでにホーム画面へ追加した iPhone では、追加し直すまで前のアイコンのまま
