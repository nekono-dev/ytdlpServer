# Tasks

## 1. 新しい版の確認

- [x] 1.1 `update_check.py` を、本体は GitHub、winget で入れたものは winget だけに問い合わせる形に変え、gyan.dev と yt-dlp・deno の GitHub への問い合わせを消す（決定 1・3）。`tests/test_update_check.py` で、問い合わせ先、winget 以外で入れたものに問い合わせないこと、前の版の記録が消えることを確かめる
- [x] 1.2 通知を本体だけにし、文を変える（決定 2・4）。同じ版を 1 回だけ知らせること、自動更新の完了は知らせ、失敗は知らせずログに残すことを、同じテストで確かめる
- [x] 1.3 `ytdlp_server.py` で確認を常に動かし、`check_updates` が切なら本体に問い合わせない（決定 1）。`tests/test_windows_app.py` を本体の通知に合わせて直す。テスト用の exe には版の番号が無いので、番号の渡し方もここで用意し、Windows 環境の CI で確かめる
- [x] 1.4 `docs/architecture.md` の確認の説明と、`docs/manual/windows.md` の「更新する」「`check_updates`」を直し、文書どうしのリンクの検査が通ることを確かめる

## 2. 設定画面

- [x] 2.1 チェックの文と、設定ファイルのひな形の説明を変え、winget 以外で入れたものは今の版だけを示す（決定 1・3）。`check_updates` が切でも winget の新しい版とボタンが出ること、winget 以外では古い記録があっても出ないことを `tests/test_settings_window.py` で確かめる
- [ ] 2.2 タブを大きくする（決定 5）。高さが拡大率 100% で 30 画素以上あることを同じテストで確かめ、CI の Windows 環境の画面の写しを UI 案と見比べる

## 3. 全体の確認

- [ ] 3.1 単体テストの全体と ruff（書き方の検査）を通し、CI の Windows 環境のテストも成功することを確かめる

## Workflow follow-up

- 整理（archive）は、元の仕様を持つ `add-windows-app` の後に行う。
- 本体の通知を利用者の PC で確かめられるのは、この変更を含む Release の、次の Release が出たとき。
