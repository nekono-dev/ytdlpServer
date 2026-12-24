# Spec Delta

## Purpose

利用者が指定する yt-dlp のオプションを、安全と確かめたものに限り、サーバ上でのコマンド実行、保存先の外への書き込み、認証情報やファイルの読み取りを防ぐ。

## ADDED Requirements

### Requirement: 許可したオプションだけの受け入れ
システムは、許可リストに載せたオプションだけを受け入れ、それ以外を含む要求を 400 で拒否しなければならない (MUST)。拒否した要求からは、解析もジョブの登録も行ってはならない (MUST NOT)。

#### Scenario: 使い方に載せているオプション
- **WHEN** `-f bestaudio[ext=m4a][language^=ja]`、`--extractor-args youtube:lang=ja`、`--merge-output-format mp4`、`--windows-filenames`、`--force-overwrites` のいずれかを指定して `/download` へ送る
- **THEN** オプションを理由に拒否されない

#### Scenario: コマンドの実行につながるオプション
- **WHEN** `options` に `--exec`、`--use-postprocessor`、`--config-locations`、`--plugin-dirs`、`--ffmpeg-location` のいずれかを含めて `/download` へ送る
- **THEN** 400 が返り、yt-dlp は起動されず、キューは変わらない

#### Scenario: 書き込み先を変えるオプション
- **WHEN** `options` に `-o infojson:/tmp/x`、`--print-to-file`、`--download-archive` のいずれかを含めて `/download` へ送る
- **THEN** 400 が返り、yt-dlp は起動されない

#### Scenario: 許可リストに無い新しいオプション
- **WHEN** 許可リストに無い名前のオプションを指定して `/download` へ送る
- **THEN** yt-dlp がそのオプションに対応しているかどうかによらず、400 が返る

#### Scenario: 後で実行する予約
- **WHEN** `options` に `--exec` を含めて `/schedule` へ送る
- **THEN** 400 が返り、予約は増えない

### Requirement: 正式な名前での指定
システムは、許可リストに載せた名前と完全に一致する指定だけを受け入れなければならない (MUST)。長いオプションの値は、空白で区切る形と `=` でつなぐ形の両方を受け入れなければならない (MUST)。

#### Scenario: 値を = でつなぐ形
- **WHEN** `--merge-output-format=mp4` を指定して送る
- **THEN** オプションを理由に拒否されない

#### Scenario: 省略形
- **WHEN** `--merge-output mp4`、または `--exec-b` を指定して送る
- **THEN** 400 が返る

#### Scenario: 短いオプションをまとめた形とつなげた形
- **WHEN** `-4uNAME`、`-xk`、`-fworst` のいずれかを指定して送る
- **THEN** 400 が返る

### Requirement: 値の過不足の検査
システムは、値を取るオプションの直後の語をそのオプションの値として扱わなければならない (MUST)。値が足りないオプションと、どのオプションの値でもない語を含む要求は、400 で拒否しなければならない (MUST)。

#### Scenario: - で始まる値
- **WHEN** `--playlist-items -3:` を指定して送る
- **THEN** `-3:` は値として扱われ、オプションを理由に拒否されない

#### Scenario: オプションと同じ文字列の値
- **WHEN** `-f --no-playlist --proxy --exec=id` を指定して送る
- **THEN** `--no-playlist` と `--exec=id` は解析と実行の両方で値として扱われ、オプションとして働かない

#### Scenario: 値が足りない
- **WHEN** `options` の最後が、値の無い `-f` である
- **THEN** 400 が返る

#### Scenario: 値を取らないオプションへの値
- **WHEN** `--force-overwrites=yes` を指定して送る
- **THEN** 400 が返る

#### Scenario: 追加の URL とオプションの終わりの記号
- **WHEN** `options` に `http://example.com/other`、または `--` を単独の語として含めて送る
- **THEN** 400 が返る

### Requirement: オプションとして読まれる URL の拒否
システムは、`-` で始まる `url` を含む要求を 400 で拒否しなければならない (MUST)。登録済みの予約とジョブの `url` も、yt-dlp を起動する前に同じ基準で検査しなければならない (MUST)。

#### Scenario: オプションの形をした URL
- **WHEN** `url` に `--config-locations=/x` を指定して `/download` または `/schedule` へ送る
- **THEN** 400 が返り、yt-dlp は起動されず、キューと予約は変わらない

#### Scenario: 登録済みの予約とジョブ
- **WHEN** `url` が `-` で始まる予約またはジョブが残っていて、それを実行する
- **THEN** yt-dlp は起動されず、予約は失敗した予約として退避され、ジョブは失敗として記録される

### Requirement: 拒否の応答
システムは、拒否の原因がオプションであれば、その名前を応答で示さなければならない (MUST)。指定された値を、応答とログに出してはならない (MUST NOT)。

#### Scenario: 値を含む指定
- **WHEN** `options` に `--password=TOPSECRET` または `-pTOPSECRET` を含めて送る
- **THEN** 応答は `--password` または `-p` を示し、`TOPSECRET` を含まない

#### Scenario: ログイン情報のオプション
- **WHEN** `options` に `--cookies`、`--username`、`--netrc` のいずれかを含めて送る
- **THEN** 400 が返り、応答は cookie プロファイルの利用を案内する

### Requirement: 登録済みジョブの検査
システムは、ジョブを実行する直前にもオプションを検査し、許可されない指定を含むジョブでは yt-dlp を起動してはならない (MUST NOT)。そのジョブは、理由とともに失敗として記録しなければならない (MUST)。

#### Scenario: 更新前に登録されたジョブ
- **WHEN** `--exec` を含むジョブがキューに残っている状態で、worker がそれを取り出す
- **THEN** yt-dlp は起動されず、ジョブは拒否の理由とともに失敗として記録される

#### Scenario: 更新前に保存された予約
- **WHEN** `--config-locations` を含む予約が残っている状態で、`/download/scheduled` を送る
- **THEN** その予約では yt-dlp は起動されず、失敗した予約として退避される
