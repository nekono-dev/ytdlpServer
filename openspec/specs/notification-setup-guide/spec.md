# notification-setup-guide Specification

## Purpose

利用者が、専門の知識がなくても、通知を受け取れるようになるまでの手順を、自分の環境に合った内容で最後まで進められるようにする。

## Requirements

### Requirement: 手順のページを別に用意する
システムは、操作画面とは別に `/setup.html` で、iPhone で通知を受け取る手順を画像付きで示さなければならない (MUST)。

#### Scenario: Windows 版の手順
- **WHEN** SSL を有効にした Windows 版で開く
- **THEN** 事前準備（IP アドレスの固定）、証明書のダウンロード、インストール、信頼、ホーム画面への追加、通知の有効化の順に出る

#### Scenario: SSL を有効にしていない Windows 版
- **WHEN** SSL が無効の Windows 版で開く
- **THEN** PC の設定画面で SSL を有効にするよう案内し、証明書の手順は出さない

#### Scenario: 証明書を消す
- **WHEN** Windows 版でページの最後を見る
- **THEN** iPhone から証明書を消す方法が書かれている

### Requirement: PC の値で IP アドレスの固定を案内する
Windows 版の事前準備は、Windows の設定画面で IP アドレスを手動で割り当てる方法を、設定画面の画像と、その PC の今の IP アドレス・サブネット マスク・ゲートウェイ・DNS で示さなければならない (MUST)。

#### Scenario: 値の表示
- **WHEN** PC の IP アドレスが 192.168.10.5 のときに開く
- **THEN** 入力する値として 192.168.10.5 と、その PC のほかの値が、表と設定画面の画像の欄の両方に出る

#### Scenario: 値を取得できない
- **WHEN** ゲートウェイなどの値を取得できない
- **THEN** その値の代わりに、PC での確かめ方を出す

#### Scenario: すでに固定している
- **WHEN** PC の IP アドレスが、すでに手動で割り当てられている
- **THEN** 固定済みで、事前準備は要らないことを示す

#### Scenario: 元に戻す
- **WHEN** 事前準備を見る
- **THEN** 自動 (DHCP) に戻す方法と、ほかの機器とアドレスが重なる場合があることが書かれている

### Requirement: Docker 版では要らない手順を出さない
Docker 版は、IP アドレスの固定と証明書の手順を出してはならない (MUST NOT)。

#### Scenario: SSL で開く
- **WHEN** Docker 版を、Cloudflare Tunnel などの SSL で開く
- **THEN** ホーム画面への追加と、通知の有効化だけが出る

#### Scenario: SSL なしで開く
- **WHEN** Docker 版を HTTP で開く
- **THEN** 「通知を受け取るためには、リバースプロキシ（nginx や Cloudflare Tunnel など）による SSL 対応を行ってください。」と出て、手順は出ない
