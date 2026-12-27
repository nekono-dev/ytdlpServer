# bilibili-video-urls Specification

## Purpose

Bilibili の動画の URL を、画面の言語や短縮の有無といった書き方の違いによらず、同じ動画として保存できるようにする。

## Requirements

### Requirement: 言語付きの動画の URL
システムは、モジュールの指定が無いとき、Bilibili の動画の URL から画面の言語を表す部分（`zh-Hans`、`en`、`ja` など）を取り除いて扱わなければならない (MUST)。何本目かの指定（`p`）は保たなければならない (MUST)。

#### Scenario: 言語付きの URL を送る
- **WHEN** `https://www.bilibili.com/zh-Hans/video/<動画>/?spm_id_from=…` を、画面か API から送る
- **THEN** その動画が保存される

#### Scenario: 何本目かの指定がある
- **WHEN** `https://www.bilibili.com/en/video/<動画>/?p=2` を送る
- **THEN** 2 本目の動画が保存される

#### Scenario: http(s) を省いた URL
- **WHEN** `bilibili.com/zh-Hans/video/<動画>/` を API で送る
- **THEN** その動画が保存される

#### Scenario: 直す前に失敗した記録の再試行
- **WHEN** 言語付きの URL のまま失敗した、前の版の記録を再試行する
- **THEN** その動画が保存される

### Requirement: 接続元の名乗り方
システムは、モジュールの指定が無いとき、Bilibili の動画の URL と短縮 URL（`b23.tv`）では、ブラウザではない User-Agent を使わなければならない (MUST)。利用者が User-Agent を指定したときは、それを使わなければならない (MUST)。

#### Scenario: 指定が無い
- **WHEN** Bilibili の動画の URL を、オプション無しで送る
- **THEN** `HTTP Error 412` にならず、動画が保存される

#### Scenario: 利用者が指定した
- **WHEN** `--add-headers User-Agent:<値>` を付けて送る
- **THEN** 利用者の値が使われる

### Requirement: 対象外の URL は変えない
システムは、標準のモジュールで、Bilibili の動画と短縮 URL 以外の URL や User-Agent を変えてはならない (MUST NOT)。

#### Scenario: 投稿者のページ
- **WHEN** `https://space.bilibili.com/<番号>/video` を送る
- **THEN** URL も User-Agent も、今までと変わらない

#### Scenario: 似た名前の別サイト
- **WHEN** `https://bilibili.com.example.com/zh-Hans/video/<動画>` を送る
- **THEN** URL も User-Agent も、今までと変わらない
