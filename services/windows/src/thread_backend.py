"""worker をコンテナではなく、同じプロセスのスレッドで動かす。使い方は DockerBackend と同じ。"""
from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from typing import TYPE_CHECKING

import jobs
import worker_run

if TYPE_CHECKING:
    from local_store import LocalStore


def release_all_leases(client: LocalStore) -> None:
    """前回の実行で残った、worker の生存の印を消す。

    同時に動くアプリは 1 つだけなので、起動した時点で生きている worker は無い。
    印が無いジョブは、dispatcher が途切れたものとして、すぐに再試行へ回す。
    """
    keys = list(client.scan_iter(match=f"{jobs.WORKER_LEASE_PREFIX}:*"))
    if keys:
        client.delete(*keys)


class ThreadBackend:
    def __init__(self) -> None:
        self.wake_event = threading.Event()
        self._lock = threading.Lock()
        self._running: dict[str, tuple[threading.Thread, threading.Event]] = {}
        self._recent_exits: deque[tuple[str, int]] = deque(maxlen=100)

    def reconcile(self) -> int:
        return self.running_count()

    def running_count(self) -> int:
        with self._lock:
            return len(self._running)

    def start_worker(self) -> None:
        worker_id = f"w-{uuid.uuid4().hex[:12]}"
        stop = threading.Event()
        thread = threading.Thread(target=self._run, args=(worker_id, stop), name=worker_id, daemon=True)
        with self._lock:
            self._running[worker_id] = (thread, stop)
        thread.start()

    def _run(self, worker_id: str, stop: threading.Event) -> None:
        code = 1
        try:
            code = worker_run.run(worker_id, stop)
        except Exception as e:  # noqa: BLE001
            print("ERROR: Unexpected error in worker thread:", e)
        finally:
            with self._lock:
                del self._running[worker_id]
                self._recent_exits.append((worker_id, code))
            self.wake_event.set()

    def pop_recent_exits(self) -> list[tuple[str, int]]:
        with self._lock:
            exits = list(self._recent_exits)
            self._recent_exits.clear()
        return exits

    def stop_all(self, timeout: float) -> None:
        """すべてに停止を指示し、終わるのを合わせて timeout 秒まで待つ。"""
        with self._lock:
            running = list(self._running.values())
        for _, stop in running:
            stop.set()
        end = time.monotonic() + timeout
        for thread, _ in running:
            thread.join(max(0, end - time.monotonic()))
            if thread.is_alive():
                print("WARNING: worker did not stop in time:", thread.name)
