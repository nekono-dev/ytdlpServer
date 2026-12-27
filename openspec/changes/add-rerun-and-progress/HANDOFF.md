# 実装を始める人へ

この変更は、計画と UI の確認まで終わっている（2026-12-27）。**アプリのコードは、まだ 1 行も変えていない**。会話の記録が無くても、このフォルダだけで始められるようにしてある。

## 始め方

1. 作業ブランチは `feature/rerun-and-progress`（push 済み。main には入っていないので、main のフォルダからはこの変更が見えない）。
   作業フォルダは `.worktree/feature-rerun-and-progress`。無ければ、元のフォルダで `node .branch-manage-workflow/bmw.mjs start feature/rerun-and-progress`。
2. `openspec-apply-change` スキルで `add-rerun-and-progress` を始める。
3. テストの環境を作る（下の「テスト」）。
4. `tasks.md` を上から進める。1〜4（再実行と進み具合）、5・6（通知）、7（Windows 版の SSL）、8（全体）の順。6.2 の Windows 版の表示は、7.1〜7.3 の値がそろうまで偽の応答で確かめる。

## 読む順番

| ファイル | 内容 |
| --- | --- |
| [proposal.md](proposal.md) | なぜ、何を変えるか |
| [specs/](specs/) | 満たす動き（6 つ）。テストの元にする |
| [design.md](design.md) | 作り方、採らなかった案とその理由、API の形、動作を確かめたコマンド |
| [ui/README.md](ui/README.md) | **見た目の基準**。画像、色・寸法・文、照合のしかた |
| [tasks.md](tasks.md) | 作業と、終わったことの確かめ方 |

## 素材（`ui/`）

| ファイル | 使い道 |
| --- | --- |
| `webui-light.png`・`webui-dark.png` | 操作画面の基準。CSS と HTML は `render.cjs` の中にある |
| `windows-first-run.png`・`windows-certificate.png`・`windows-settings.png` | Windows の画面の基準。元は `windows.html`（`#qr`・`#settings` で切り替え） |
| `setup-windows.png`・`setup-others.png` | 手順のページの基準。元は `setup.html`。**実装の出発点として、文と見た目を写して使う** |
| `windows-ip-assignment.png`・`windows-ip-edit.png` | 手順のページに**そのまま載せる**、Windows 11 の設定画面の画像。`services/web/src/` へ写す |
| `icon.svg`・`qr-example.svg` | 基準の画像を作るためのもの。実装には使わない |

## 利用者が決めたこと（変えない）

- 右スワイプが再実行、左スワイプは今までどおり削除。完了の行だけ、中央のダイアログで確認する。
- 再実行は番号を付けずに上書きする。新しい URL で名前が重なるときは `名前_001` の形にする。
- 映像と音声の合成中も、割合を出す。
- 通知の切り替えは、下のタブの「サイト」の右の「通知」タブに置く。完了と失敗は端末ごとに切り替える。タブの履歴は通知の履歴で、ダウンロードや状況の記録とは別に扱う（2026-12-27）。
- 通知は iPhone のホーム画面のアプリで受ける。完了と失敗の両方を、動画ごとに 1 件、有効にした全端末へ送る。
- 機能は、Docker 版と Windows 版の両方に入れる。
- Windows 版の規定は HTTP。初回のダイアログ（案 A）で SSL を選ばせ、**SSL を勧めない**。設定に時間がかかることと、SSL なしで始められることを示す。
- IP アドレスの固定は、ルーターではなく Windows の設定画面で行う手順にし、その PC の実際の値を見せる。
- Docker 版で証明書は配らない。SSL なしで手順のページを開いたら、リバースプロキシの案内だけを出す。
- UI は基準の画像から離れない。
- iPhone と Windows PC の実機での確認は、完了の条件にしない。指摘を受けてマニュアルを直す。

## 計画のときに決めたこと（利用者に伝え、指摘が無かったもの）

- 番号は 3 桁で、999 の次は `_1000`。
- 上書きは、取得が成功してから置き換える。失敗した通常のダウンロードの再試行は、今の動き（途中から続ける）のまま。
- 手順のページの値は、URL ではなくサーバから読む。
- 初回のダイアログを「×」で閉じたら SSL なし。前の版から更新した人には出さない。

次の 4 つは、引き継ぎのときに決めた。最初の報告で利用者に伝える。

- 手順のページは日本語だけ。操作画面の文と通知は、英語にも対応する。
- 通知の文（`specs/push-notification`）と、API の入口の名前（`design.md`）。
- yt-dlp が無い PC で SSL を選んだら、先に足りないものを入れてもらい、動き始めた後に証明書の画面を出す。
- 画像に無い状態の文と、完了の行の再実行のボタン（`ui/README.md`）。

## 止まって利用者に確かめる場面

- 画面を作る作業（4.1・4.2・6.1・6.2・7.4）は、基準と実装を並べた画像を見せて、了承を得てから完了にする。
- 仕様と画像が食い違うとき、または基準どおりに作れないとき。
- 検証サーバ（8.2）は自由に変えてよい。本番には触らない。

## 注意

- **main へのマージは、本番への反映と同じ**。自動更新が、CI の後に確認なしで本番へ入れる。マージは利用者が行う。
- `bmw finish` は PR を作り、作業フォルダを消す。すべての作業が終わってから実行する。途中の保存は、コミットと `git push`（このブランチへの push は許可済み）。
- `ui/render.cjs` は今の操作画面に案を重ねて撮る。実装を始めた後に動かすと、基準の画像が壊れる。
- 利用者とは日本語で話し、専門用語は言い換える。コードのコメントと文書も日本語で書く。
- 使える環境に Windows は無い。Windows だけの動きは、CI の `windows-unit` と `windows` で確かめる（PR を作るか、`gh workflow run ci.yml --ref feature/rerun-and-progress` で動く）。

## テスト

```sh
python3 -m venv .venv    # Python 3.12
.venv/bin/pip install -r services/api/requirements.txt -r services/worker/requirements.txt -r services/browser/requirements.txt
npm ci
.venv/bin/python -m unittest discover -s tests
PATH="$PWD/.venv/bin:$PATH" npx playwright test --trace off
```

実装前の結果（2026-12-27）: 単体テストは 457 件が成功（うち 47 件は、Windows や Redis が要るため飛ばされる）。ブラウザのテストは 138 件すべて成功（約 2 分）。
途中で止めた Playwright は、偽のサーバ（ポート 18081〜18085）を残すことがある。次の実行が始まらないときは、残りを止める。
