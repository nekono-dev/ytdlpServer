# Install guide

[日本語](install.md) | English

To run it on a Windows PC without Docker, use the [Windows app](windows.md) (Japanese).

These steps are for Ubuntu 24.04. On other systems, install Docker and Docker Compose (v2), then start from step 2.
The documents marked (Japanese) are in Japanese only.

> **Warning**: The web UI and the API have no authentication. Use them only inside your LAN. When you use them from outside, always restrict who can connect with Cloudflare Access. See [Access from outside](cloudflare.md) (Japanese).

## 1. Install Docker

```sh
sudo apt update
sudo apt install git docker.io docker-compose-v2
sudo gpasswd --add $USER docker
newgrp docker
```

Docker is ready if `docker compose version` prints a version.

## 2. Choose where to save videos

```sh
git clone https://github.com/nekono-dev/ytdlpServer.git
cd ytdlpServer
```

In `docker-compose.yml`, find `volumes` under `dispatcher` and change `/mnt` to the folder where you want to save videos. Keep `:/download` as it is.

```yml
dispatcher:
  volumes:
    - /home/user/videos:/download
```

To save to a NAS, [mount it](#save-to-a-nas) first.

## 3. Start

```sh
docker compose up -d --build
```

## 4. Check that it works

```sh
docker compose ps
```

When every service is `Up`, open `http://<IP address>:8080/` in your browser. Send a video URL, and the video is saved to the folder you chose in step 2.

Next, see [Using the web UI](webui_en.md) or [Downloading with the API](download.md) (Japanese). You can change settings such as the number of simultaneous downloads in [Operation and settings](operation.md) (Japanese).

## Choose a configuration

To use HTTPS or Cloudflare Tunnel, use a different compose file.

| Configuration     | `<file>`                        | Web UI URL                                                    | API URL                              |
| ----------------- | ------------------------------- | ------------------------------------------------------------- | ------------------------------------ |
| HTTP (default)    | `docker-compose.yml`            | `http://<IP address>:8080/`                                   | `http://<IP address>:5000/download`  |
| HTTPS (nginx)     | `docker-compose.nginx.yml`      | `https://<IP address>/`, `http://<IP address>:8080/`          | `https://<IP address>/download`      |
| Cloudflare Tunnel | `docker-compose.cloudflare.yml` | The hostname set in Cloudflare, `http://<IP address>:8080/`   | `/download` on the same hosts        |

Set the save location from step 2 in the file you use, and add `-f <file>` to every command.

```sh
docker compose -f <file> up -d --build
```

- HTTPS (nginx) uses a self-signed certificate, so your browser shows a warning.
- For Cloudflare Tunnel, set up Access before you start the server. See [Access from outside](cloudflare.md) (Japanese). Ports 5000 and 8080 stay open to your LAN.
- In every configuration, you can also call the API on the same host and port as the web UI, for example at `/download`.
- To follow new versions automatically (off by default), see [Automatic updates](operation.md#自動で更新する) (Japanese).
- When you update from an older version, add `--remove-orphans`. Otherwise the unused `nginx` container stays and keeps port 443 in use. See [Operation and settings](operation.md#新しい版に更新する) (Japanese).

## Save to a NAS

This example mounts a NAS (Samba) at `/mnt/video`.

```sh
sudo apt install cifs-utils
sudo mkdir -p /mnt/video /etc/smb-credentials
sudo touch /etc/smb-credentials/.pw
sudo chmod 600 /etc/smb-credentials/.pw
sudo nano /etc/smb-credentials/.pw
```

Write the NAS user name and password in the file.

```conf
username=<user name>
password=<password>
```

Add this line to `/etc/fstab`.

```conf
//<NAS IP address>/<share name>   /mnt/video   cifs  nofail,_netdev,x-systemd.automount,credentials=/etc/smb-credentials/.pw,file_mode=0666,dir_mode=0777  0  0
```

Mount it, and check that you can see the files on the NAS.

```sh
sudo systemctl daemon-reload
sudo mount -a
ls /mnt/video
```

Then set the save location in [step 2](#2-choose-where-to-save-videos) to `/mnt/video:/download`.
