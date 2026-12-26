"""記録をファイル (LocalStore) に置いたとき、開き直した後も続きから動くこと。"""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from helpers import LocalStore, load_service


class RestartTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.mkdtemp()
        self.path = str(Path(tempfile.mkdtemp()) / "data.db")
        self.store = LocalStore(self.path)
        self.addCleanup(lambda: self.store.close())

    def reopen(self) -> None:
        self.store.close()
        self.store = LocalStore(self.path)

    def api(self) -> object:
        self.m = load_service("api", self.dir, self.store)
        self.m.EXECUTOR = mock.Mock()   # 解析を待っている状態にする
        return self.m.app.test_client()

    def work(self, output: tuple[bool, str] = (True, "ok")) -> None:
        worker = load_service("worker", self.dir, self.store)
        sys.modules["download"].SAVEDIR = Path(tempfile.mkdtemp())
        with mock.patch.object(worker, "run_yt_dlp", return_value=output):
            self.assertEqual(worker.run("w1", threading.Event()), 0)

    def statuses(self, client: object) -> dict[str, str]:
        return {j["url"]: j["status"] for j in client.get("/jobs").json["jobs"]}

    def test_everything_accepted_is_kept(self) -> None:
        client = self.api()
        job = {"id": "q-1", "url": "https://x/queued", "options": ["-f", "b"], "savedir": None, "filename": "題名"}
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", return_value=[job]):
            self.assertEqual(client.post("/download", json={"url": "https://x/queued"}).status_code, 200)
        self.assertEqual(client.post("/schedule", json={"url": "https://x/later", "options": "-f b"}).status_code, 200)
        self.assertEqual(client.post("/download", json={"url": "https://x/probing", "async": True}).status_code, 202)
        self.m.cookies.mark_expired(self.store, "nico")

        self.reopen()
        client = self.api()
        self.assertEqual(self.m.intakes.recover(self.store), 1, "解析の途中だったものは、再試行できる失敗になる")
        self.assertEqual(self.statuses(client), {"https://x/queued": "queued", "https://x/probing": "failed"})
        self.assertEqual([r["url"] for r in client.get("/schedule").json], ["https://x/later"])
        self.assertEqual(self.store.hget("ytdlp:auth:profile:nico", "status"), "expired")
        self.assertEqual(client.post("/download/retry").json["count"], 1)
        r = client.post("/download/scheduled", json={"count": "all", "async": True})
        self.assertEqual((r.status_code, r.json["count"]), (202, "1"))

        self.work()
        self.reopen()
        self.assertEqual(self.statuses(self.api()), {
            "https://x/queued": "completed", "https://x/probing": "probing", "https://x/later": "probing"})

    def test_job_running_at_power_loss_is_retried(self) -> None:
        self.store.rpush("ytdlp:queue", '{"id": "j", "url": "https://x/1", "options": [], "filename": "f"}')
        worker = load_service("worker", self.dir, self.store)
        worker.jobs.acquire_lease(self.store, "gone", 60)
        raw = worker.jobs.take_from_queue(self.store, "gone")
        worker.jobs.commit_from_processing(self.store, "gone", "j", worker.json.loads(raw), 100)

        self.reopen()
        worker.jobs.release_lease(self.store, "gone")   # 起動時に、残っていた印を消す
        self.assertEqual(worker.jobs.reclaim_stale(self.store, inprogress_stale=100, ttl=100), 1)
        self.work()
        self.assertEqual(self.statuses(self.api()), {"https://x/1": "completed"})


if __name__ == "__main__":
    unittest.main()
