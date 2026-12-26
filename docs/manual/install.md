# 導入

日本語 | [English](install_en.md)

[使い方の目次](README.md)

Docker を使わずに Windows の PC で動かすなら、[Windows 版](windows.md)を使う。

Ubuntu 24.04 での手順。ほかの環境では、Docker と Docker Compose（v2）を用意して 2 から進める。

> **注意**: 画面と API には認証が無い。LAN の中だけで使う。外から使うときは、Cloudflare Access で利用者を必ず制限する。詳しくは[公開範囲](operation.md#公開範囲)。

## 1. Docker を用意する

```sh
sudo apt update
sudo apt install git docker.io docker-compose-v2
sudo gpasswd --add $USER docker
newgrp docker
```

`docker compose version` で版が表示されればよい。

## 2. 保存先を決める

```sh
git clone https://github.com/nekono-dev/ytdlpServer.git
cd ytdlpServer
```

`docker-compose.yml` の `dispatcher` の `volumes` にある `/mnt` を、動画を保存するフォルダに変える。`:/download` はそのまま残す。

```yml
dispatcher:
  volumes:
    - /home/user/videos:/download
```

NAS に保存するときは、先に [NAS をマウント](#保存先に-nas-を使う)する。

## 3. 起動する

```sh
docker compose up -d --build
```

## 4. 動作を確認する

```sh
docker compose ps
```

全サービスが `Up` になっていれば、ブラウザで `http://<IPアドレス>:8080/` を開く。動画の URL を送ると、2 で決めたフォルダに保存される。

次は[画面で操作する](webui.md)、または [API でダウンロードする](download.md)。同時に実行する数などは[運用と設定](operation.md)で変えられる。

## 使う構成を選ぶ

HTTPS や Cloudflare Tunnel で使うときは、別の compose ファイルを使う。

| 構成              | `<ファイル>`                    | 画面の URL                                            | API の URL                          |
| ----------------- | ------------------------------- | ----------------------------------------------------- | ----------------------------------- |
| HTTP（基本）      | `docker-compose.yml`            | `http://<IPアドレス>:8080/`                           | `http://<IPアドレス>:5000/download` |
| HTTPS（nginx）    | `docker-compose.nginx.yml`      | `https://<IPアドレス>/`、`http://<IPアドレス>:8080/`  | `https://<IPアドレス>/download`     |
| Cloudflare Tunnel | `docker-compose.cloudflare.yml` | Cloudflare で設定したホスト名、`http://<IPアドレス>:8080/` | 同左の `/download`             |

2 の保存先はファイルごとに書き換える。以降のコマンドには `-f <ファイル>` を付ける。

```sh
docker compose -f <ファイル> up -d --build
```

- HTTPS（nginx）は自己署名証明書を使うため、ブラウザに警告が出る。
- Cloudflare Tunnel は、起動する前に[外部から使う](cloudflare.md)の手順で Access を設定する。LAN 向けの 5000 番と 8080 番も公開されたままになる。
- どの構成でも、API は画面と同じホスト名とポートの `/download` などでも呼べる。
- 新しい版に自動で合わせるときは、[自動で更新する](operation.md#自動で更新する)を参照（既定では無効）。
- 以前の版から更新するときは、[新しい版に更新する](operation.md#新しい版に更新する)を参照。

## 保存先に NAS を使う

NAS（Samba）を `/mnt/video` にマウントする例。

```sh
sudo apt install cifs-utils
sudo mkdir -p /mnt/video /etc/smb-credentials
sudo touch /etc/smb-credentials/.pw
sudo chmod 600 /etc/smb-credentials/.pw
sudo nano /etc/smb-credentials/.pw
```

開いたファイルに、NAS のユーザ名とパスワードを書く。

```conf
username=<ユーザ名>
password=<パスワード>
```

`/etc/fstab` に次の 1 行を加える。

```conf
//<NASのIPアドレス>/<共有名>   /mnt/video   cifs  nofail,_netdev,x-systemd.automount,credentials=/etc/smb-credentials/.pw,file_mode=0666,dir_mode=0777  0  0
```

マウントし、NAS の中身が見えることを確かめる。

```sh
sudo systemctl daemon-reload
sudo mount -a
ls /mnt/video
```

[2](#2-保存先を決める) の保存先を `/mnt/video:/download` にする。
