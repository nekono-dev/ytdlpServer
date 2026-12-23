# Spec Delta

## MODIFIED Requirements

### Requirement: 失敗ジョブの再試行の解除
`POST /download/retry` は、`failed` 状態のジョブの `failed_count` を 0 にし、リトライ上限に達していたジョブを再び対象にしなければならない（SHALL）。本文の `ids`（ジョブ id の配列、省略可）が指定された場合は、その id の `failed` ジョブだけを対象にし、省略された場合は `failed` の全ジョブを対象にする。`ids` が文字列の配列でない場合、または本文が JSON のオブジェクトとして読めない場合は HTTP 400。応答は HTTP 200 と、戻したジョブ数 `count`（数値）。1 件以上戻した場合は dispatcher へ起床を通知する。

#### Scenario: 上限に達したジョブを戻す
- **WHEN** `failed_count` が上限に達した failed ジョブがある状態で本文なしで呼ぶ
- **THEN** その `failed_count` は 0 になり、`count` に数えられる

#### Scenario: 同時に worker が取得したジョブ
- **WHEN** 走査の間に worker がそのジョブを `in_progress` へ移した
- **THEN** 空の記録を作り直さず、`count` に数えない

#### Scenario: 指定したジョブだけ戻す
- **WHEN** `{"ids": ["a-1"]}` で呼び、`failed` のジョブが `a-1` と `b-2` の 2 件ある
- **THEN** `a-1` だけ `failed_count` が 0 になり、`count` は 1。`b-2` は変わらない

#### Scenario: 存在しない id
- **WHEN** `failed` に無い id だけ、または空の配列を指定する
- **THEN** HTTP 200 で `count` は 0。何も変わらず、通知もしない

#### Scenario: ids の形式違反
- **WHEN** `{"ids": "a-1"}`（配列でない）を指定する
- **THEN** HTTP 400 を返し、何も変更しない

#### Scenario: 読めない本文
- **WHEN** JSON として解釈できない本文を送る
- **THEN** HTTP 400 を返し、全件の再試行として扱わない
