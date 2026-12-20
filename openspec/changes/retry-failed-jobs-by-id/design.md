# Design

## Context

現行の `retry_failed_jobs` は `ytdlp:jobs:failed:*` を走査し、各キーの `failed_count` だけを `HSET` で 0 にする（走査中に worker が `in_progress` へ移した記録を壊さない工夫が入っている）。proposal.md を参照。

## Goals / Non-Goals

**Goals:** 指定した id だけを戻せる。本文なしの呼び出しは従来どおり。
**Non-Goals:** ログイン待ちジョブの強制再実行（cookie が有効に戻るまで対象外のまま）、`completed` のジョブの再実行。

## Decisions

- **`ids` は本文の任意項目**: 新しい入口を増やさず、既存の `POST /download/retry` を拡張する。本文なしでも従来どおり動くため互換を保てる。
- **指定時は走査せず、キーを直接指定する**（`ytdlp:jobs:failed:<id>`）: 全件走査を避けられる。従来と同じ `HSET` の戻り値判定で、直前に消えたキーの作り直しを防ぐ。
- 代替案: `/download/retry/<id>`。→ 複数指定ができず却下。

## Risks / Trade-offs

- id は保存名を元にした文字列で、`:` を含みうる（キー名の末尾を id とみなす実装との整合）→ 指定された id をそのままキーに使い、`*` などのパターン文字を含む値は拒否する。
