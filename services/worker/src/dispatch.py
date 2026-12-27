"""dispatcher の本体。ジョブがあるときだけ worker を起動する。

ここでは yt-dlp・ffmpeg を使わず、
Redis からはジョブの件数と状態 (URL・オプションは読まない) だけを見る。
"""
from __future__ import annotations

import os
import threading
import time
from typing import TYPE_CHECKING

import jobs

if TYPE_CHECKING:
    from collections.abc import Callable

    import redis

EVENTS_CHANNEL = "ytdlp:events"
BACKOFF_BASE = 5
BACKOFF_MAX = 60


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


class Config:
    def __init__(self) -> None:
        self.retry_count = _env_int("RETRY_COUNT", 5)
        self.redis_ttl = _env_int("REDIS_TTL", 30 * 24 * 60 * 60)
        self.worker_max = _env_int("WORKER_MAX", 1)
        self.scan_interval = _env_int("DISPATCH_SCAN_INTERVAL", 30)
        self.lease_ttl = _env_int("LEASE_TTL", 60)
        self.inprogress_stale = _env_int("INPROGRESS_STALE", 21600)
        self.stop_timeout = _env_int("STOP_GRACE", 20) + 10


class Dispatcher:
    """on_check_update は、yt-dlp の新版の確認を頼まれたときに呼ぶ。"""

    def __init__(self, cfg: Config, backend, redis_client: redis.Redis,
                 on_check_update: Callable[[], None] = lambda: None) -> None:
        self.cfg = cfg
        self.backend = backend
        self.redis = redis_client
        self.on_check_update = on_check_update
        self.stopping = threading.Event()
        self.wake = threading.Event()
        self._consecutive_failures = 0

    def run(self) -> None:
        running = self.backend.reconcile()
        print(
            f"INFO: dispatcher starting. "
            f"worker_max={self.cfg.worker_max} running={running}")
        threading.Thread(target=self._pubsub_loop, daemon=True).start()
        threading.Thread(target=self._backend_wake_bridge, daemon=True).start()
        try:
            self._main_loop()
        finally:
            print("INFO: dispatcher stopping running workers...")
            self.backend.stop_all(timeout=self.cfg.stop_timeout)

    def stop(self) -> None:
        """run() を終わらせる。動いている worker は run() が止める。"""
        self.stopping.set()
        self.wake.set()

    def _backend_wake_bridge(self) -> None:
        while not self.stopping.is_set():
            if self.backend.wake_event.wait(timeout=1):
                self.backend.wake_event.clear()
                self.wake.set()

    def _pubsub_loop(self) -> None:
        while not self.stopping.is_set():
            try:
                pubsub = self.redis.pubsub()
                pubsub.subscribe(EVENTS_CHANNEL)
                for message in pubsub.listen():
                    if self.stopping.is_set():
                        break
                    if message.get("type") != "message":
                        continue
                    if message.get("data") == "check_update":
                        self.on_check_update()
                    else:
                        self.wake.set()
            except Exception as e:  # noqa: BLE001
                print("WARNING: Redis pub/sub error (retrying):", e)
                if self.stopping.wait(timeout=5):
                    break

    def _consume_exits(self) -> None:
        for worker_id, rc in self.backend.pop_recent_exits():
            if rc == 0:
                self._consecutive_failures = 0
                continue
            self._consecutive_failures += 1
            print(f"WARNING: worker {worker_id} exited with code {rc}")
            if worker_id:
                # リースの失効を待たず、続く回収で直ちに再実行の対象にする
                try:
                    jobs.release_lease(self.redis, worker_id)
                except Exception as e:  # noqa: BLE001
                    print("WARNING: Failed to release lease:", e)

    def _backoff_seconds(self) -> float:
        if self._consecutive_failures <= 0:
            return 0
        return min(
            BACKOFF_MAX, BACKOFF_BASE * (2 ** (self._consecutive_failures - 1)))

    def _main_loop(self) -> None:
        next_allowed_start = 0.0
        while not self.stopping.is_set():
            self._consume_exits()
            try:
                reclaimed = jobs.reclaim_stale(
                    self.redis, inprogress_stale=self.cfg.inprogress_stale,
                    ttl=self.cfg.redis_ttl, retry_count=self.cfg.retry_count)
                if reclaimed:
                    print(f"INFO: reclaimed {reclaimed} interrupted job(s)")
            except Exception as e:  # noqa: BLE001
                print("WARNING: reclaim_stale failed:", e)

            now = time.time()
            if now >= next_allowed_start:
                try:
                    running = self.backend.running_count()
                except Exception as e:  # noqa: BLE001
                    print("WARNING: Failed to count running workers:", e)
                    running = self.cfg.worker_max
                free = max(0, self.cfg.worker_max - running)
                if free > 0:
                    try:
                        pending = jobs.count_pending_targets(
                            self.redis, self.cfg.retry_count, cap=free)
                    except Exception as e:  # noqa: BLE001
                        print("WARNING: Failed to count pending jobs:", e)
                        pending = 0
                    to_start = min(free, pending)
                    for _ in range(to_start):
                        self._start_one()
                    backoff = self._backoff_seconds()
                    if backoff:
                        next_allowed_start = time.time() + backoff

            self.wake.wait(timeout=self.cfg.scan_interval)
            self.wake.clear()

    def _start_one(self) -> None:
        try:
            self.backend.start_worker()
        except Exception as e:  # noqa: BLE001
            print("ERROR: Failed to start worker:", e)
            self._consecutive_failures += 1
