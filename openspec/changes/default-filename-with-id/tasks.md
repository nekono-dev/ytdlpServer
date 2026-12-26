# Tasks

## 1. ファイル名の規則

- [ ] 1.1 上限の 200 バイトを `services/common/filenames.py` に移し、worker から使う。`tests/test_worker_runtime.py` が通る
- [ ] 1.2 `services/api/src/function.py` で、`namefield` が空のときの名前を `題名 [ID]` にする。`tests/test_api.py` で、指定なし・再生リスト・題名なし・長い題名（worker の `output_target` と同じ上限に収まる）・長い ID・`namefield` の指定ありを確かめる
- [ ] 1.3 `docs/architecture.md` と `docs/manual/download.md` に規則を書く。`tests/test_docs.py` が通る

## 2. 画面

- [ ] 2.1 ファイル名欄の薄い文字を「空なら「タイトル [動画の ID]」」にし、`en.js` も合わせる。`tests/test_i18n.py` が通り、320px の幅で欠けずに読める
- [ ] 2.2 `docs/manual/webui.md` と `webui_en.md` に既定の名前を書く。`tests/test_docs.py` が通る

## 3. 全体の確認

- [ ] 3.1 Python のテストと e2e をすべて通す
- [ ] 3.2 検証サーバで、指定なしで送った実際の動画が `題名 [ID].拡張子` で保存されることを確かめる
