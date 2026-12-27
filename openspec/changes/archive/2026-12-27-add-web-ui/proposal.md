# Proposal

## Why

ダウンロードの操作は API しか無く、ブラウザから使えない。オプションも毎回書く必要がある。画面を設ければ、LAN でも Cloudflare Tunnel 越しでも同じ操作ができ、外からの利用は Cloudflare Access（利用者を確かめてから通す仕組み）で制限できる。

## What Changes

- スマートフォン中心の操作画面を設ける。URL の送信、後で実行、状況の確認と再試行、サイトごとの設定、cookie のログインを 1 つの画面にまとめる。今の cookie 保存用の画面はこれに置き換える。
- 画面を配信し、api と browser へ中継する入口（`web`）を設ける。8080 番は `web` が受け、browser は直接公開しない。
- サイトごとの設定（ドメイン、オプション、保存先、ファイル名）を api に保存する。画面が読み、今の `/download` に入れて送る。API を直接呼んだときには適用しない。
- api に次を足す。既存の呼び出し方の動作は変えない。
  - サイトごとの設定の読み書き
  - ダウンロードの状況の一覧
  - 解析の完了を待たずに応答する受け付け方（`"async": true`）
- ログインの操作も Tunnel 越しに使えるようにする。Access を必須とし、別のサイトからの操作を入口で拒否する。
- 動画を手元の端末へ保存する機能は作らない。

## Capabilities

### New Capabilities

- `web-ui`: 利用者がブラウザで、ダウンロードの依頼・状況の確認・サイトの設定・ログインを行う画面の動作
- `site-settings`: ドメインごとのダウンロードの設定の保存と、URL に合う設定の決め方
- `download-status`: 解析を待たない受け付けと、受け付けからダウンロードの完了までの状況の提供
- `web-gateway`: 画面・API・ログイン用ブラウザを 1 つの入口で受け、許す相手だけを通す動作

### Modified Capabilities

なし（`openspec/specs/` に既存の仕様は無い）。

## Impact

- コード: `services/web`（新規。`services/nginx` を置き換える）、`services/api/src/main.py`、`services/common`、`services/browser`（画面の配信をやめる）
- 構成: 3 つの compose。`settings/` を新しく作り、api だけが読み書きする
- テスト: 画面のテストを新しい画面へ移す。api の単体テストを足す
- 紹介: `landing/`（新規。GitHub Pages で公開するランディングページ）
- 文書: `README.md`、`docs/architecture.md`、`docs/development.md`、`docs/manual/`
- 既存の利用者: API の 5000 番、HTTPS の 443 番、`BROWSER_UI_URL` の値は、そのまま使える
