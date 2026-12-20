# Spec Delta

## ADDED Requirements

### Requirement: 3 つのアプリは同一の cookie 規則に従う
API・worker・browser は、プロファイル名の検証、cookie ファイルの保存形式と置き場、プリセットの内容、サイトからのプロファイルの選択、ログイン要求の判定、禁止オプションの規則について、同一の定義を使わなければならない（SHALL）。

#### Scenario: browser が保存した cookie
- **WHEN** browser がプロファイル `niconico` の cookie を保存する
- **THEN** API と worker が同じプロファイルとして読み、同じ状態（`valid` など）と判定する

#### Scenario: 定義の食い違い
- **WHEN** 3 つのアプリの cookie 処理の定義（`cookies.py`・`presets.json`）、または YouTube 既定の補い方に差がある状態で CI を実行する
- **THEN** CI が失敗する

### Requirement: YouTube の既定引数は解析時と実行時で同じ
API が解析（probe）で補う YouTube の既定引数と、worker が実行で補う引数は、同一の規則で決まらなければならない（SHALL）。

#### Scenario: 利用者が player_client を指定
- **WHEN** `--extractor-args youtube:player_client=web` を指定する
- **THEN** 解析時も実行時も、その値のまま使われる
