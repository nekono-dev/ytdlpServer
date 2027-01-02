# ytdlp Server

[日本語](README.md) | English

> [!IMPORTANT]
> This repository has moved to [nlabo-org/ytdlpServer](https://github.com/nlabo-org/ytdlpServer). It is no longer updated here.
> If you use the Docker version, [switch the source](docs/manual/operation.md#取得元を-nlabo-org-に切り替える最初の-1-回だけ) (Japanese). If you use the Windows app, update it to v2.1.0; it will then check the new repository for updates.

[ytdlp Server](https://ytdlpserver.nlabo.org/) runs yt-dlp on your own server and saves videos there.

## Overview

Send a URL from your phone's browser or the API, and the server downloads and saves the video.
Options and save locations can be set for each site. Sites that require login are also supported.

There is no built-in authentication. Use it inside your LAN, or [restrict access with Cloudflare Access](docs/manual/cloudflare.md) (Japanese) when you use it from outside.

## More info

- [Install guide](docs/manual/install_en.md) (Docker)
- [Windows app](docs/manual/windows.md) (no Docker needed; Japanese)
- [Using the web UI](docs/manual/webui_en.md)
- [All documents](docs/README.md) (Japanese)
