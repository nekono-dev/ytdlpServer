"""Docker 版の api の起動。Redis へつなぎ、待ち受けを始める。本体は api_app.py。"""
from __future__ import annotations

import os
import sys
import threading
from typing import TYPE_CHECKING

from waitress import serve

import api_app
import intakes
import push
import store

if TYPE_CHECKING:
    from redis import Redis

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
PORT = int(os.environ.get("PORT", "5000"))


def connect() -> Redis | None:
    """Redis へつなぐ。つながらなければ終了する (DEBUG のときだけ、無しで続ける)。"""
    try:
        client = store.connect(REDIS_URL)
        client.ping()
    except Exception as e:
        if api_app.DEBUG_MODE:
            print("WARNING: Could not connect to Redis (debug mode) — continuing:", e)
            return None
        print("ERROR: Could not connect to Redis:", e)
        sys.exit(1)
    print("INFO: Connected to Redis at", REDIS_URL)
    return client


def main() -> None:
    client = api_app.redis_client = connect()
    interrupted = intakes.recover(client) if client else 0
    if interrupted:
        print("WARNING: marked interrupted requests as failed:", interrupted)
    if client:
        threading.Thread(target=api_app.THUMBNAILS.prune_forever, args=(client,), daemon=True).start()
        threading.Thread(target=push.send_forever, args=(client,), daemon=True).start()
    print("INFO: Start ytdlpServer port:", PORT)
    serve(api_app.app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
