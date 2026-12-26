"""Docker 版の worker の起動。1 件だけ実行して終わる。本体は worker_run.py。"""
from __future__ import annotations

import os
import signal
import socket
import sys
import threading
import time

import redis

import worker_run

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")


def main() -> int:
    try:
        worker_run.redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
        worker_run.redis_client.ping()
        print("INFO: Connected to Redis:", REDIS_URL)
    except Exception as e:
        print("ERROR: Failed to connect to Redis:", e)
        return 1

    print("INFO: Worker started — processing at most one job then exit")
    worker_id = os.environ.get("WORKER_ID") or (
        f"{socket.gethostname()}-{os.getpid()}-{int(time.time() * 1000)}")
    stop_requested = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        print(f"INFO: Signal {signum} received — interrupting current job")
        stop_requested.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)
    return worker_run.run(worker_id, stop_requested)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("INFO: KeyboardInterrupt received — shutting down worker gracefully")
        sys.exit(0)
