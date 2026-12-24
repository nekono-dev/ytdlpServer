#!/bin/sh
# yt-dlp の更新は dispatcher (services/worker) が一括で行う。
# ここでは起動するだけで、更新・定期再起動 (旧 SERVER_TTL) は行わない。
exec python3 -u /workspace/main.py
