# playlist-selection Specification

## Purpose

再生リストを含む URL を送ったときに、利用者が開いていた 1 本だけを保存し、リスト全体は、リストそのものを送ったときに限って保存する。

## Requirements

### Requirement: 動画を指す URL では 1 本だけ
システムは、URL が動画と再生リストの両方を指すとき、オプションの指定が無くても、その動画だけを保存の対象にしなければならない (MUST)。

#### Scenario: 動画とリストの両方を指す URL
- **WHEN** `watch?v=<動画>&list=<リスト>` の URL を、オプション無しで送る
- **THEN** 登録されるジョブは、その動画の 1 件だけになる

#### Scenario: リストだけを指す URL
- **WHEN** `playlist?list=<リスト>` の URL を送る
- **THEN** リストの動画が 1 本ずつのジョブとして登録される

#### Scenario: リスト全体を明示する
- **WHEN** `watch?v=<動画>&list=<リスト>` の URL を `--yes-playlist` 付きで送る
- **THEN** リストの動画が 1 本ずつのジョブとして登録される
