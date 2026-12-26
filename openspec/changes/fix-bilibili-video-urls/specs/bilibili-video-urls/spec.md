# Spec Delta

## Purpose

Bilibili の動画の URL を、画面の言語や短縮の有無といった書き方の違いによらず、同じ動画として保存できるようにする。

## ADDED Requirements

### Requirement: 言語付きの動画の URL
システムは、Bilibili の動画の URL に画面の言語を表す部分（`zh-Hans`、`zh-Hant`、`en`、`ja` など）が含まれるとき、それが無い URL と同じ動画として扱わなければならない (MUST)。何本目かの指定（`p`）は保たなければならない (MUST)。

#### Scenario: 言語付きの URL を送る
- **WHEN** `https://www.bilibili.com/zh-Hans/video/<動画>/?spm_id_from=…` を送る
- **THEN** その動画が保存される

#### Scenario: 何本目かの指定がある
- **WHEN** `https://www.bilibili.com/en/video/<動画>/?p=2` を送る
- **THEN** 2 本目の動画が保存される

#### Scenario: http(s) を省いた URL
- **WHEN** `bilibili.com/zh-Hans/video/<動画>/` を送る
- **THEN** その動画が保存される

#### Scenario: 直す前に失敗した記録の再試行
- **WHEN** 言語付きの URL のまま失敗した記録を再試行する
- **THEN** その動画が保存される

### Requirement: 接続元の名乗り方
システムは、Bilibili の動画の URL と短縮 URL（`b23.tv`）では、解析と保存の両方で、ブラウザではない User-Agent を使わなければならない (MUST)。利用者が User-Agent を指定したときは、それを使わなければならない (MUST)。

#### Scenario: 指定が無い
- **WHEN** Bilibili の動画の URL を、オプション無しで送る
- **THEN** `HTTP Error 412` にならず、動画が保存される

#### Scenario: 利用者が指定した
- **WHEN** `--add-headers "User-Agent:<値>"` を付けて送る
- **THEN** 利用者の値が使われる

### Requirement: 対象外の URL は変えない
システムは、Bilibili の動画と短縮 URL 以外では、URL も User-Agent も変えてはならない (MUST NOT)。

#### Scenario: 投稿者のページ
- **WHEN** `https://space.bilibili.com/<番号>/video` を送る
- **THEN** URL も User-Agent も、今までと変わらない

#### Scenario: 似た名前の別サイト
- **WHEN** `https://bilibili.com.example.com/zh-Hans/video/<動画>` を送る
- **THEN** URL も User-Agent も、今までと変わらない
