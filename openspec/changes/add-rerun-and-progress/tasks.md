# Tasks

## 1. ファイル名の番号

- [x] 1.1 番号を `_001` の形にする（`jobs.reserve_output_name`）。`tests/test_worker_runtime.py` を直し、999 を超える場合を足して通ることを確かめる
- [x] 1.2 `docs/manual/download.md` の番号の説明を直し、`tests/test_docs.py` が通ることを確かめる

## 2. 完了の再実行（サーバ側）

- [x] 2.1 `POST /download/retry` で指定の完了の記録を積み直す。`tests/test_api_web.py` で、完了の指定・`ids` の省略・2 回の呼び出しを確かめる
- [x] 2.2 `overwrite` のジョブを一時フォルダに取得して置き換える。worker のテストで、成功・失敗・中断・再試行・前のファイル無し・長い名前を確かめ、Redis の代わりの保存（`local_store`）でも通ることを確かめる
- [x] 2.3 `docs/manual/api.md` と `docs/architecture.md` に再実行とファイルの扱いを書き、`tests/test_docs.py` が通ることを確かめる

## 3. 進み具合（サーバ側）

- [x] 3.1 yt-dlp の出力を読みながら進み具合を記録する。`tests/fake_ytdlp.py` に進み具合の出力を足し、記録される値・`output` に行が残らないこと・書き込み失敗でも成功することをテストで確かめる
- [x] 3.2 合成の割合を ffmpeg の書き出しから求める。長さがある場合と無い場合をテストで確かめ、実物の yt-dlp と ffmpeg で映像と音声を合成して割合が増えることを確かめる
- [x] 3.3 `GET /jobs` で `progress` を返し、`docs/manual/api.md` に項目を書く。`tests/test_api_web.py` で実行中と終了後を確かめる

## 4. 画面

- [x] 4.1 右スワイプの再実行、確認のダイアログ、完了の行のボタンを作り、`en.js` に英語を足す。`tests/e2e/web-app.spec.ts` で仕様の場面を確かめ、`tests/test_i18n.py` が通ることを確かめる。基準（`ui/README.md`）と並べた画像を利用者に見せて了承を得る
- [x] 4.2 進み具合のバーを作り、e2e で取得中・量が不明・合成中・仕上げ中の表示を確かめ、明るい配色と暗い配色の両方で、基準（`ui/README.md`）と並べた画像を利用者に見せて了承を得る
- [x] 4.3 `docs/manual/webui.md` と `webui_en.md` に操作と表示を書き、`tests/test_docs.py` が通ることを確かめる

## 5. 通知（サーバ側）

- [x] 5.1 通知の暗号化と送信を作る。RFC 8291 の例の値と、偽の配信先への送信（成功・404・410・通信できない）をテストで確かめる
- [x] 5.2 端末の登録・解除の API と、宛先の検査を作る。`tests/test_api_web.py` で、配信先ではない宛先が 400 になり通信しないことを確かめ、`docs/manual/api.md` に書く
- [x] 5.3 完了・再試行を使い切った失敗・ログイン待ち・解析の失敗を列へ積み、api のスレッドで送る。仕様の場面ごとの件数を、Redis と `local_store` の両方のテストで確かめる
- [x] 5.4 nginx と Windows 版の入口に行き先を足し、`cryptography` を Docker 版と Windows 版の部品に加える。イメージの組み立て、`tests/compose-smoke.sh`、`tests/test_licensing.py` が通ることを確かめる
- [x] 5.5 `docs/architecture.md` に通知の流れと保存するキーを書き、`tests/test_docs.py` が通ることを確かめる

- [x] 5.6 端末ごとの通知の種類と、通知の履歴（`GET /push/history`）を作る。テストで、種類ごとの送り分け、登録した端末が無いときの記録、30 日より古い履歴が消えること、状況の記録を消しても残ることを確かめ、`docs/manual/api.md` と `docs/architecture.md` に書く

## 6. 通知（画面と手順のページ）

- [x] 6.1 `sw.js` と「通知」タブ（切り替え、種類の切り替え、通知の履歴）と、使えない開き方の案内を作り、`en.js` に英語を足す。e2e で、有効・無効・許可しない・使えない開き方・種類の切り替え・履歴の有無を確かめ、基準（`ui/README.md`）と並べた画像を利用者に見せて了承を得る
- [ ] 6.2 `setup.html` と `GET /setup/info` を作る。e2e で、Windows 版（SSL 有効・無効・固定済み・値が取れない）と Docker 版（SSL あり・なし）の表示と、実際の値が入ることを確かめ、基準（`ui/README.md`）と並べた画像を利用者に見せて了承を得る
- [x] 6.3 `ui/windows-ip-*.png`（撮影済み）をページに入れ、入力欄の上に実際の値を重ねる。e2e で、幅 320px・390px・640px のどれでも値が欄の中に収まり、表と同じ値であることを確かめる
- [ ] 6.4 `docs/manual/webui.md`・`webui_en.md`・`cloudflare.md` に通知の使い方を書き、`tests/test_docs.py` と `tests/test_i18n.py` が通ることを確かめる

## 7. Windows 版の SSL

- [ ] 7.1 発行元とサーバの証明書を作り、期限とアドレスの変更で作り直す。テストで、名前の制限（`example.com` の証明書が OpenSSL の検証で失敗し、LAN のアドレスでは成功すること）、期限、作り直しの後も同じ発行元であること、配布物に鍵が無いことを確かめる
- [ ] 7.2 入口に SSL のポートを足す。`tests/test_gateway.py` で、HTTP と SSL の両方で画面・API・ログインの WebSocket・LAN の外の拒否を確かめ、ポートが使えない場合も確かめる
- [ ] 7.3 PC の IP アドレス・サブネット マスク・ゲートウェイ・DNS・自動か手動かを取得する。CI の Windows で、実際の値が取れることを確かめる
- [ ] 7.4 初回のダイアログ（案 A）と QR コードの画面、設定画面の SSL の欄を作る。`tests/test_settings_window.py` で、初回だけ出ること、Enter と閉じる操作、yt-dlp が無いときの順番、設定の保存を確かめ、CI の Windows で撮った画面で、基準（`ui/README.md`）と並べた画像を利用者に見せて了承を得る
- [ ] 7.5 `docs/manual/windows.md`（「HTTPS にもできない」の記述も直す）に SSL と証明書の扱いを書き、`tests/test_docs.py` が通ることを確かめる

## 8. 全体の確認

- [ ] 8.1 単体テストと e2e をすべて実行し、CI の Windows のテストも通ることを確かめる
- [ ] 8.2 検証サーバ（192.168.3.240）に Docker 版を配置し、実際の動画で、合成の割合の表示・再実行の上書き・失敗時に前のファイルが残ること・名前の番号を確かめる
- [ ] 8.3 実機（iPhone・利用者の Windows PC）で確かめていない項目を、PR の本文と報告に一覧で書く。実機での確認そのものは行わず、指摘があればマニュアルと画面を直す
