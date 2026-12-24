# Spec Delta

## Purpose

利用者が指定する yt-dlp のオプションによって、サーバ上でのコマンド実行、保存先の外への書き込み、認証情報やファイルの読み取りが起きないようにする。

## ADDED Requirements

### Requirement: コマンド実行につながるオプションの拒否
システムは、コマンドの実行、またはプログラム・プラグイン・設定ファイルの読み込みにつながるオプションを含む要求を、400 で拒否しなければならない (MUST)。拒否した要求からは、解析もジョブの登録も行ってはならない (MUST NOT)。

#### Scenario: コマンドを実行するオプション
- **WHEN** `options` に `--exec`、`--exec-before-download`、`--use-postprocessor` のいずれかを含めて `/download` へ送る
- **THEN** 400 が返り、yt-dlp は起動されず、キューは変わらない

#### Scenario: 設定・プラグイン・プログラムの場所の指定
- **WHEN** `options` に `--config-locations`、`--plugin-dirs`、`--ffmpeg-location` のいずれかを含めて `/download` へ送る
- **THEN** 400 が返り、yt-dlp は起動されない

#### Scenario: 後で実行する予約
- **WHEN** `options` に `--exec` を含めて `/schedule` へ送る
- **THEN** 400 が返り、予約は増えない

### Requirement: 書き込み先を変えるオプションの拒否
システムは、書き込み先のパスを利用者が指定できるオプションを含む要求を、400 で拒否しなければならない (MUST)。

#### Scenario: 種類を指定した出力先
- **WHEN** `options` に `-o infojson:/tmp/x` または `--output=infojson:/tmp/x` を含めて送る
- **THEN** 400 が返る

#### Scenario: ファイルへ書き出すオプション
- **WHEN** `options` に `--print-to-file` または `--download-archive` を含めて送る
- **THEN** 400 が返る

### Requirement: 認証情報とサーバ内ファイルを読むオプションの拒否
システムは、認証情報を指定するオプション、およびサーバ内のファイルを入力として読むオプションを含む要求を、400 で拒否しなければならない (MUST)。

#### Scenario: 認証情報のオプション
- **WHEN** `options` に `--cookies`、`--username`、`--netrc-cmd`、`-2` のいずれかを含めて送る
- **THEN** 400 が返り、応答は cookie プロファイルの利用を案内する

#### Scenario: サーバ内のファイルを読むオプション
- **WHEN** `options` に `--batch-file`、`--load-info-json`、`--enable-file-urls` のいずれかを含めて送る
- **THEN** 400 が返る

### Requirement: 書き方を変えた指定の拒否
システムは、拒否するオプションを、省略形・値をつなげた形・短いオプションをまとめた形で指定した場合も拒否しなければならない (MUST)。オプションの終わりを示す `--` も拒否しなければならない (MUST)。

#### Scenario: 長いオプションの省略形
- **WHEN** `options` に `--netrc-cm` または `--exec-b` を含めて送る
- **THEN** 400 が返る

#### Scenario: 短いオプションをまとめた形
- **WHEN** `options` に `-4uNAME` または `-xo/tmp/x` を含めて送る
- **THEN** 400 が返る

#### Scenario: オプションの終わりの記号
- **WHEN** `options` に `--` を単独の語として含めて送る
- **THEN** 400 が返る

### Requirement: 通常のオプションの受け入れ
システムは、拒否の対象でないオプションを、今までどおり受け入れなければならない (MUST)。拒否の対象と名前の先頭が同じだけのオプションを、拒否してはならない (MUST NOT)。

#### Scenario: 使い方に載せているオプション
- **WHEN** `-f bestaudio[ext=m4a][language^=ja]`、`--extractor-args youtube:lang=ja`、`--merge-output-format mp4`、`--windows-filenames`、`--force-overwrites` のいずれかを指定して送る
- **THEN** 要求は受け付けられる

#### Scenario: 名前の先頭が同じオプション
- **WHEN** `--print title` を指定して送る
- **THEN** `--print-to-file` と取り違えず、要求は受け付けられる

#### Scenario: 値をつなげた短いオプションと負の値
- **WHEN** `-fworst`、または `--playlist-items -3:` を指定して送る
- **THEN** 値の文字を短いオプションと取り違えず、要求は受け付けられる

### Requirement: 拒否の応答
システムは、拒否したオプションの名前を応答で示さなければならない (MUST)。指定された値を、応答とログに出してはならない (MUST NOT)。

#### Scenario: 値を含む指定
- **WHEN** `options` に `--password=TOPSECRET` を含めて送る
- **THEN** 応答は `--password` を示し、`TOPSECRET` を含まない

### Requirement: 登録済みジョブの検査
システムは、ジョブを実行する直前にもオプションを検査し、拒否の対象を含むジョブでは yt-dlp を起動してはならない (MUST NOT)。そのジョブは、理由とともに失敗として記録しなければならない (MUST)。

#### Scenario: 更新前に登録されたジョブ
- **WHEN** `--exec` を含むジョブがキューに残っている状態で、worker がそれを取り出す
- **THEN** yt-dlp は起動されず、ジョブは拒否の理由とともに失敗として記録される
