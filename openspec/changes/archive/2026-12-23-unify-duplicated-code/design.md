# Design

## Context

各アプリのイメージは別々で、ビルドコンテキストが異なる（api・dispatcher はリポジトリ直下、browser は `browserServer/`）。api の Dockerfile はすでに `workerServer/src/updater.py` を直接コピーしている。proposal.md を参照。

## Goals / Non-Goals

**Goals:** 正本を 1 つにする、または食い違いを CI で必ず検出する。挙動を変えない。
**Non-Goals:** アプリの分割・統合、cookie ストアの形式の変更、共通パッケージの公開。

## Decisions

- **方式 A（採用）: `common/` を正本にし、各 Dockerfile でコピーする**。api・worker は既存の updater.py と同じ方法でコピーでき、browser はビルドコンテキストを直下に変える必要がある。
- **方式 B: 複製を残し、CI で 3 つの同一性を検査する**。変更が最小だが、複製自体は残る。
- 代替案 C: 共通パッケージ化（pip）。→ 過剰。
- 方式 A に決めた。browser のビルドコンテキストの変更は、3 つの compose の `build` と `browserServer/Dockerfile` の `COPY` の書き換えだけで済み、複製自体が無くなるため。
- `common/` の内容は、`cookies.py`・`presets.json`・`ytdlp_options.py`（`with_youtube_defaults`）。イメージ内では従来と同じ場所（`/workspace`）に置かれるので、import の書き方は変わらない。
- アプリの `src/` に複製が戻っていないこと、各 Dockerfile が `common/` をコピーすることを、`tests/test_cookies.py` で検査する。

## Risks / Trade-offs

- ビルドコンテキストの変更で、イメージのビルドが壊れる → 3 つの compose で `docker compose build` を確認する。
- 単体テストが各アプリのパスを前提にしている → テストの import 経路を確認する。
