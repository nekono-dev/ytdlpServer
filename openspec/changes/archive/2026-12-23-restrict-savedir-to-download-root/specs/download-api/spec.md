# Spec Delta

## ADDED Requirements

### Requirement: savedir は保存先ルートの外を指さない
API は、正規化した `savedir` が `.` または `..` の場合（空白を除いた結果が空でなく、これらのどちらかに一致する場合）、HTTP 400 と `{"message": ...}` で拒否しなければならない（SHALL）。ジョブは作らない。

#### Scenario: 親ディレクトリを指す
- **WHEN** `savedir` に `..` を指定して `/download` に POST する
- **THEN** HTTP 400 を返し、ジョブは作られない

#### Scenario: 正規化で `..` になる
- **WHEN** `savedir` に ` .. `（前後に空白）を指定する
- **THEN** HTTP 400 を返す

#### Scenario: `/schedule` でも同じ
- **WHEN** `savedir` に `..` を指定して `/schedule` に POST する
- **THEN** HTTP 400 を返し、予約は登録されない

#### Scenario: 通常の名前
- **WHEN** `savedir` に `a..b` を指定する
- **THEN** 受け付けられ、そのまま `a..b` が使われる
