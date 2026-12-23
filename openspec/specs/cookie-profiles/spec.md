# cookie-profiles Specification

## Purpose

ログインが必要なサイトの動画を取得するために、cookie を「プロファイル」として保存・選択・失効判定し、ログインが必要なときに利用者へ知らせる仕組みを定める。現行の実装の挙動を書き起こしたもの。

## Requirements

### Requirement: プロファイルの保存形式
プロファイルは、共有ボリューム（`COOKIE_DIR`、既定 `/cookies`）の `<プロファイル名>.txt` に Netscape 形式で保存しなければならない（SHALL）。名前は `[A-Za-z0-9_-]{1,64}` に一致しなければならない。保存は一時ファイル経由で置き換え、権限を 0600 とし、読み手に書きかけの内容を見せない。

#### Scenario: 不正な名前
- **WHEN** `auth_profile` に `../x` を指定する
- **THEN** HTTP 400 になり、ファイルは読み書きされない

### Requirement: cookie の一時コピーによる実行
yt-dlp へ cookie を渡すとき、システムは保存済みファイルの一時コピーを使い、実行後に yt-dlp が cookie を更新していれば、保存先へ原子的に書き戻さなければならない（SHALL）。更新が無ければ書き戻さない。yt-dlp が失敗した場合でも、更新があれば書き戻す。一時コピーは必ず削除する。

#### Scenario: yt-dlp が cookie を更新した
- **WHEN** yt-dlp が一時コピーの内容を書き換えて終了する
- **THEN** 保存済みの `<プロファイル名>.txt` が更新後の内容になる

#### Scenario: プロファイルのファイルが無い
- **WHEN** 指定したプロファイルのファイルが存在しない
- **THEN** ログイン要求として扱われ、yt-dlp は実行されない

### Requirement: ログ出力での cookie の秘匿
実行コマンドをログへ出力するとき、`--cookies` の値は `<cookies>` に置き換えなければならない（SHALL）。

#### Scenario: コマンドのログ
- **WHEN** cookie 付きで yt-dlp を実行する
- **THEN** ログに cookie ファイルのパスが現れない

### Requirement: プロファイルの定義
プロファイルの定義（名前・表示名・開始 URL・対象ドメイン）は、リポジトリ同梱のプリセット（`presets.json`）と、cookie ストア内の履歴（`profiles.json`）の 2 種類から成らなければならない（SHALL）。プリセットは `youtube`・`niconico`・`instagram`・`x`・`bilibili` の 5 件。履歴のうちプリセットと同名のものは無視する。不正な定義（名前の形式違反、http/https 以外の開始 URL、ドメインが空など）は読み飛ばす。

#### Scenario: プリセットと同名の履歴
- **WHEN** 履歴に `youtube` という名前の定義がある
- **THEN** プリセットの `youtube` が使われる

### Requirement: URL からのプロファイルの自動選択
`auth_profile` が指定されていない場合、システムは URL のホスト名が、いずれかの定義の対象ドメインと一致するか、そのサブドメインであるプロファイルを選ばなければならない（SHALL）。プリセット、履歴の順に最初に一致したものを使う。cookie が有効（`valid`）な場合に限り、そのプロファイルで解析・実行する。

#### Scenario: サブドメインの一致
- **WHEN** URL のホストが `www.nicovideo.jp` で、`niconico` の cookie が有効
- **THEN** `niconico` プロファイルで解析する

#### Scenario: cookie が未保存または失効
- **WHEN** 一致したプロファイルの cookie が無い、または失効している
- **THEN** cookie なしで解析する。ログイン不要の動画はそのまま取得できる

#### Scenario: 明示指定が優先
- **WHEN** `auth_profile` を指定し、URL のサイトに別のプロファイルが対応している
- **THEN** 指定したプロファイルを使う

### Requirement: プロファイルの状態
プロファイルの状態は、cookie ファイルが無ければ `missing`、失効の記録（Redis `ytdlp:auth:profile:<名前>`）があり、その時刻が cookie ファイルの更新時刻以降であれば `expired`、それ以外は `valid` としなければならない（SHALL）。cookie を保存し直せば、再起動なしで `valid` に戻る。Redis を読めない場合は `valid` として扱う。

#### Scenario: 再ログイン
- **WHEN** 失効したプロファイルの cookie が、失効の記録より新しく保存される
- **THEN** 状態は `valid` になる

### Requirement: ログイン要求の判定
yt-dlp の出力に `login required`、`use --cookies-from-browser or --cookies for the authentication`、`sign in to confirm`、`cookies are no longer valid`（大文字小文字を区別しない）、またはプロファイル未登録の内部メッセージのいずれかが含まれる場合、システムはログイン要求と判定しなければならない（SHALL）。

#### Scenario: niconico の出力
- **WHEN** 出力が `Sensitive content, login required. Use --cookies, ...`
- **THEN** ログイン要求と判定される

### Requirement: ログイン要求の応答（401）
ダウンロード要求の時点でログインが必要な場合、API は HTTP 401 と、`error: "login_required"`、`reason`、`auth_profile`、`message`、`login_url` を持つ JSON を返さなければならない（SHALL）。`reason` は `cookie_missing`（対応するプロファイルが無い）、`profile_unknown`（プロファイルの cookie が未保存）、`cookie_expired`（失効）のいずれか。ジョブは作らない。

#### Scenario: 明示指定したプロファイルが未保存
- **WHEN** 未保存のプロファイルを `auth_profile` に指定して POST する
- **THEN** 解析を行わず、`reason=profile_unknown` の 401 を返す

#### Scenario: 解析で cookie が効かない
- **WHEN** 有効なはずのプロファイルで解析し、yt-dlp がログイン要求を返す
- **THEN** そのプロファイルを失効扱いにし、`reason=cookie_expired` の 401 を返す

#### Scenario: 対応するプロファイルが無い
- **WHEN** プロファイルが無く、URL に対応する定義も無いサイトでログイン要求になる
- **THEN** `reason=cookie_missing`、`auth_profile=null` の 401 を返す

### Requirement: ログイン画面への案内
`BROWSER_UI_URL` が設定されている場合、`login_url` は `<BROWSER_UI_URL>/?profile=<名前>&start_url=<URLのオリジン>` の形でなければならない（SHALL）。設定されていなければ `null`（worker の記録では空文字）とする。

#### Scenario: 未設定
- **WHEN** `BROWSER_UI_URL` が空
- **THEN** 401 応答の `login_url` は `null`

### Requirement: 認証情報の持ち込みの禁止
認証情報や cookie をリクエストから直接渡す経路は、`auth_profile` のみでなければならない（SHALL）。`options` のログイン関連オプションは download-api の規則で拒否される。

#### Scenario: options での指定
- **WHEN** `options` に `--netrc-cmd` を含める
- **THEN** HTTP 400 になる

### Requirement: 3 つのアプリは同一の cookie 規則に従う
API・worker・browser は、プロファイル名の検証、cookie ファイルの保存形式と置き場、プリセットの内容、サイトからのプロファイルの選択、ログイン要求の判定、禁止オプションの規則について、同一の定義を使わなければならない（SHALL）。

#### Scenario: browser が保存した cookie
- **WHEN** browser がプロファイル `niconico` の cookie を保存する
- **THEN** API と worker が同じプロファイルとして読み、同じ状態（`valid` など）と判定する

#### Scenario: 定義の食い違い
- **WHEN** いずれかのアプリが、共有の定義を使わず独自の定義を持つ状態で CI を実行する
- **THEN** CI が失敗する

### Requirement: YouTube の既定引数は解析時と実行時で同じ
API が解析（probe）で補う YouTube の既定引数と、worker が実行で補う引数は、同一の規則で決まらなければならない（SHALL）。

#### Scenario: 利用者が player_client を指定
- **WHEN** `--extractor-args youtube:player_client=web` を指定する
- **THEN** 解析時も実行時も、その値のまま使われる
