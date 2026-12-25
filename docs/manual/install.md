# 導入

[使い方の目次](README.md)

## 保存先に NAS を使う（任意）

動画の保存先に NAS (Samba) を使う場合、導入前に、動画を保存するサーバでマウントしておく。  
以降、保存先は `/mnt/video` として記載する。

```sh
sudo apt install cifs-utils

sudo mkdir -p /mnt/video
```

`/etc/fstab` に追記する。

```conf
//192.168.3.120/Videos   /mnt/video   cifs  nofail,_netdev,x-systemd.automount,user=<ユーザ名>,password=<パスワード>,file_mode=0666,dir_mode=0777  0  0
```

認証情報を別ファイルにする場合は、`user=...,password=...` を `credentials=/etc/smb-credentials/.pw` に置き換える。

```sh
sudo mkdir -p /etc/smb-credentials/
cat << EOF | sudo tee /etc/smb-credentials/.pw
username=<ユーザ名>
password=<パスワード>
EOF
sudo chmod 600 /etc/smb-credentials/.pw
```

マウントする。

```sh
sudo mount -a
```

## 使う構成を選ぶ

用途に応じて、使う compose ファイルを 1 つ選ぶ。以降の手順の `<ファイル>` に、選んだファイル名を指定する。

| 構成              | `<ファイル>`                    | 画面の URL                                            | API の URL                          |
| ----------------- | ------------------------------- | ----------------------------------------------------- | ----------------------------------- |
| HTTP（基本）      | `docker-compose.yml`            | `http://<IPアドレス>:8080/`                           | `http://<IPアドレス>:5000/download` |
| HTTPS（nginx）    | `docker-compose.nginx.yml`      | `https://<IPアドレス>/`、`http://<IPアドレス>:8080/`  | `https://<IPアドレス>/download`     |
| Cloudflare Tunnel | `docker-compose.cloudflare.yml` | Cloudflare で設定したホスト名、`http://<IPアドレス>:8080/` | 同左の `/download`             |

どの構成でも、API は画面と同じホスト名とポートの `/download` などでも呼べる。

- HTTPS（nginx）は自己署名証明書を使う。
- Cloudflare Tunnel は、起動する前に[外部から使う](cloudflare.md)の手順で Access を設定する。LAN 向けの 5000 番と 8080 番も公開されたままになる。

> **注意**: 画面と API には認証が無い。Cloudflare Tunnel を使う場合は、Cloudflare Access で利用者を必ず制限する。詳しくは[公開範囲](operation.md#公開範囲)。

## 1. Docker をインストールする

```sh
sudo apt update
sudo apt install docker.io
sudo gpasswd --add $USER docker
newgrp docker
```

docker-compose をインストールする。

```sh
sudo curl -SL https://github.com/docker/compose/releases/download/v2.4.1/docker-compose-linux-x86_64 -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose
docker-compose --version
```

## 2. 保存先を設定する

`<ファイル>` の `dispatcher` の `volumes` を編集する（`<ホスト側>:<コンテナ側>`）。worker は、ジョブがあるときだけ dispatcher が起動する（常駐しない）ため、`worker` サービス自体は無い。

```yml
dispatcher:
  volumes:
    - /mnt/video:/download
```

## 3. 起動する

```sh
docker-compose -f <ファイル> up -d --build
```

操作画面が無かった版から更新するときは、`--remove-orphans` も付ける。使わなくなったコンテナ（`nginx`）が残り、443 番がふさがるのを防ぐ。

同時に動く worker の最大数は `WORKER_MAX`（既定 1）で指定する。

```sh
WORKER_MAX=4 docker-compose -f <ファイル> up -d --build
```

## 4. 動作確認する

```sh
docker-compose -f <ファイル> ps
```

全サービスが `Up` になっていることを確認し、ブラウザで画面の URL を開く。  
`405` が返れば API は動作している（HTTPS の場合は URL を `https://...` にし、`-k` を付ける）。

```sh
curl -s -o /dev/null -w "%{http_code}\n" http://<IPアドレス>:5000/download
```

Redis のキューは `http://<IPアドレス>:5540`（Redis Insight）で確認できる。

次は[画面で操作する](webui.md)、または [API でダウンロードする](download.md)。設定できる項目は[運用と設定](operation.md)を参照。
