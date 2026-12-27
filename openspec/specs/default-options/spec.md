# default-options Specification

## Purpose

利用者が何も設定しなくても、多くの機器で再生できる mp4 で保存されるようにする。

## Requirements

### Requirement: 規定のオプション
システムは、画面から送るオプションの規定値を `--format bv*+ba/best --merge-output-format mp4` にしなければならない (MUST)。保存済みのサイトの設定は書き換えてはならない (MUST NOT)。

#### Scenario: 設定していないサイト
- **WHEN** 設定を保存していないサイトの URL を、画面から送る
- **THEN** 規定値のオプションで送られる

#### Scenario: 以前に保存した設定
- **WHEN** 以前の規定値 `--format bv*+ba/best` が保存されたサイトの設定を開く
- **THEN** 保存されたオプションがそのまま表示され、そのまま使われる

### Requirement: 音声だけの保存との組み合わせ
システムは、規定値が入ったまま音声だけの保存を選んだとき、規定の `--format` と `--merge-output-format` を外さなければならない (MUST)。

#### Scenario: 規定値のまま音声だけにする
- **WHEN** オプションが規定値のまま「音声だけ保存する」を入れる
- **THEN** オプションは `-x --audio-format m4a` だけになる
