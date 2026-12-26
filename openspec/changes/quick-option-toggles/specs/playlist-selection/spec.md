# Spec Delta

## Purpose

再生リストを含む URL を送ったときに、リスト全体と、開いていた 1 本のどちらを保存するかを、利用者が選べるようにする。

## ADDED Requirements

### Requirement: 1 本だけの指定
システムは、`--no-playlist` を指定した要求で、URL が動画と再生リストの両方を指すとき、その動画だけを保存の対象にしなければならない (MUST)。

#### Scenario: 動画とリストの両方を指す URL
- **WHEN** `watch?v=<動画>&list=<リスト>` の URL を `--no-playlist` 付きで送る
- **THEN** 登録されるジョブは、その動画の 1 件だけになる

#### Scenario: 指定しない
- **WHEN** 同じ URL を `--no-playlist` 無しで送る
- **THEN** リストの動画が 1 本ずつのジョブとして登録される

#### Scenario: リストだけを指す URL
- **WHEN** `playlist?list=<リスト>` の URL を `--no-playlist` 付きで送る
- **THEN** 選ぶべき 1 本が無いため、リストの動画がすべて登録される
