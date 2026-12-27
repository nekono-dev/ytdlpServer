"""worker をスレッドで動かす部分 (services/windows/src/thread_backend.py) の単体テスト。"""
import importlib
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, LocalStore, load_service

SRC = str(ROOT / "services/windows/src")


class ThreadBackendTest(unittest.TestCase):
    def setUp(self) -> None:
        self.path = str(Path(tempfile.mkdtemp()) / "data.db")
        self.store = LocalStore(self.path)
        self.load()
        self.release = threading.Event()   # 偽の yt-dlp を終わらせる
        self.peak = self.now = 0
        self.lock = threading.Lock()
        self.addCleanup(self.release.set)

    def load(self) -> None:
        self.worker = load_service("worker", tempfile.mkdtemp(), self.store, extra=("dispatch",))
        sys.modules["download"].SAVEDIR = Path(tempfile.mkdtemp())
        sys.modules.pop("thread_backend", None)
        sys.path.insert(0, SRC)
        self.addCleanup(sys.path.remove, SRC)
        self.t = importlib.import_module("thread_backend")
        self.dispatch = sys.modules["dispatch"]

    def fake_run(self, job: dict, on_process_start: object = None, **_: object) -> tuple[bool, str]:
        stopped = threading.Event()
        proc = mock.Mock()
        proc.poll.return_value = None
        proc.send_signal.side_effect = lambda _s: stopped.set()
        proc.job.stop.side_effect = stopped.set
        with self.lock:
            self.now += 1
            self.peak = max(self.peak, self.now)
        on_process_start(proc)
        while not (stopped.wait(0.02) or self.release.is_set()):
            pass
        with self.lock:
            self.now -= 1
        return not stopped.is_set(), "ok"

    def start(self, worker_max: int) -> threading.Thread:
        cfg = self.dispatch.Config()
        cfg.worker_max, cfg.stop_timeout = worker_max, 5
        self.backend = self.t.ThreadBackend()
        self.d = self.dispatch.Dispatcher(cfg, self.backend, self.store)
        patch = mock.patch.object(self.worker, "run_yt_dlp", side_effect=self.fake_run)
        patch.start()
        self.addCleanup(patch.stop)
        thread = threading.Thread(target=self.d.run, daemon=True)
        thread.start()
        self.addCleanup(self.d.stop)
        return thread

    def until(self, condition: object, message: str) -> None:
        end = time.monotonic() + 10
        while not condition():
            if time.monotonic() > end:
                self.fail(message)
            time.sleep(0.02)

    def add(self, *ids: str) -> None:
        self.store.rpush("ytdlp:queue", *(json.dumps(
            {"id": i, "url": "https://x/1", "options": [], "filename": i}) for i in ids))
        self.store.publish("ytdlp:events", "queued")

    def count(self, status: str) -> int:
        return len(list(self.store.scan_iter(match=f"ytdlp:jobs:{status}:*")))

    def test_runs_up_to_the_limit_until_queue_is_empty(self) -> None:
        self.add("a", "b", "c", "d", "e")
        self.start(2)
        self.until(lambda: self.now == 2, "2 つ同時に動かない")
        time.sleep(0.2)
        self.assertEqual((self.peak, self.backend.running_count()), (2, 2))
        self.release.set()
        self.until(lambda: self.count("completed") == 5, "すべては終わらない")
        self.assertEqual(self.peak, 2)
        self.add("f")   # 空になった後も、通知で動き出す (定期の確認は 30 秒ごと)
        self.until(lambda: self.count("completed") == 6, "通知で動かない")

    def test_stop_then_restart_resumes_without_consuming_retry(self) -> None:
        self.add("a", "b")
        thread = self.start(1)
        self.until(lambda: self.now == 1, "動かない")
        self.d.stop()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual((self.now, self.backend.running_count(), self.count("in_progress")), (0, 0, 0))
        self.assertEqual(self.store.hget("ytdlp:jobs:failed:a", "failed_count"), "0")
        self.store.close()

        self.store = LocalStore(self.path)
        self.load()
        self.release.set()
        self.start(1)
        self.until(lambda: self.count("completed") == 2, "再起動の後に続きが動かない")

    def test_job_cut_by_crash_is_retried_at_once(self) -> None:
        jobs = self.worker.jobs
        self.add("a", "b")
        for worker_id in ("dead1", "dead2"):
            jobs.acquire_lease(self.store, worker_id, 60)
            raw = jobs.take_from_queue(self.store, worker_id)
            if worker_id == "dead1":   # もう 1 件は、取り出した直後に落ちたもの
                jobs.commit_from_processing(self.store, worker_id, "a", json.loads(raw), 100)
        self.t.release_all_leases(self.store)
        self.release.set()
        self.start(1)
        self.until(lambda: self.count("completed") == 2, "途切れたジョブが動かない")

    def test_stop_requested_before_process_starts(self) -> None:
        stop = threading.Event()
        proc = mock.Mock()
        proc.poll.return_value = None

        def slow_start(_job: dict, on_process_start: object = None, **_: object) -> tuple[bool, str]:
            stop.set()
            time.sleep(0.5)            # 停止の指示が、起動より先に届く
            on_process_start(proc)
            return False, "killed"
        with mock.patch.object(self.worker, "run_yt_dlp", side_effect=slow_start), \
                mock.patch.object(self.worker.ytdlp_process, "stop") as stopped:
            self.assertEqual(self.worker._execute({"id": "j"}, stop)[0], "interrupted")
        stopped.assert_called_with(proc, self.worker.STOP_GRACE)

    def test_failed_thread_is_reported(self) -> None:
        backend = self.t.ThreadBackend()
        with mock.patch.object(self.worker, "run", side_effect=RuntimeError("boom")):
            backend.start_worker()
            self.assertTrue(backend.wake_event.wait(5))
        ((_, code),) = backend.pop_recent_exits()
        self.assertEqual((code, backend.running_count(), backend.pop_recent_exits()), (1, 0, []))


if __name__ == "__main__":
    unittest.main()
