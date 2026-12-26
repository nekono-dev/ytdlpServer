"""Docker 版の dispatcher の起動。終了の合図の受け取りと、yt-dlp の更新も行う。本体は dispatch.py。"""
from __future__ import annotations

import os
import signal
import socket
import sys
import threading
from typing import TYPE_CHECKING

import updater
from backends import DockerBackend
from dispatch import Config, Dispatcher
from store import connect

if TYPE_CHECKING:
    from redis import Redis

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")


def update_loop(client: Redis, cfg: updater.UpdaterConfig,
                requested: threading.Event, stopping: threading.Event) -> None:
    """yt-dlp の新版を定期的に確かめる。requested が立てば、すぐに確かめる。"""
    updater.check_and_update(client, cfg)
    while not stopping.is_set():
        if requested.wait(timeout=60):
            requested.clear()
            updater.check_and_update(client, cfg, force=True)
        else:
            updater.check_and_update(client, cfg)


def main() -> int:
    cfg = Config()
    try:
        client = connect(REDIS_URL)
        client.ping()
        print("INFO: Connected to Redis:", REDIS_URL)
    except Exception as e:  # noqa: BLE001
        print("ERROR: Failed to connect to Redis:", e)
        return 1

    backend = DockerBackend(
        docker_host=os.environ.get("DOCKER_HOST", "tcp://docker-proxy:2375"),
        self_id=os.environ.get("DISPATCH_SELF_ID") or socket.gethostname(),
        worker_command=["python3", "-u", "/workspace/main.py"],
        stop_timeout=cfg.stop_timeout)
    update_requested = threading.Event()
    dispatcher = Dispatcher(cfg, backend, client, update_requested.set)

    def handle_signal(signum: int, _frame: object) -> None:
        print(f"INFO: dispatcher received signal {signum}, shutting down")
        dispatcher.stop()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    threading.Thread(
        target=update_loop, daemon=True,
        args=(client, updater.UpdaterConfig.from_env(), update_requested, dispatcher.stopping)).start()
    dispatcher.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
