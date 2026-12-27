"""進み具合の読み取りと記録。yt-dlp の代わりに fake_ytdlp.py を子プロセスとして動かす。"""
from __future__ import annotations

import json
import os
import shlex
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, FakeRedis, load_service

FAKE = str(ROOT / "tests/fake_ytdlp.py")


class ProgressTest(unittest.TestCase):
    def setUp(self) -> None:
        self.download = tempfile.mkdtemp()
        os.environ["DOWNLOAD_DIR"] = self.download
        self.redis = FakeRedis()
        self.m = load_service("worker", tempfile.mkdtemp(), self.redis)
        self.progress = sys.modules["progress"]
        self.written: list[dict] = []
        for patcher in (
                mock.patch.object(self.progress, "INTERVAL", 0),
                mock.patch.object(
                    sys.modules["ytdlp_process"], "command",
                    lambda args, options, tail: [sys.executable, FAKE, *args, *options, *tail]),
                mock.patch.dict(os.environ, {
                    "FAKE_LOG": str(Path(self.download) / ".log"), "FAKE_STEP": "0.5"})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_job(self, url: str, job_id: str = "j") -> None:
        self.redis.rpush("ytdlp:queue", json.dumps({"id": job_id, "url": url, "options": [], "filename": "f"}))
        original = self.m.jobs.record_progress

        def spy(client: object, key: str, worker_id: str, value: dict) -> None:
            original(client, key, worker_id, value)
            self.written.append(json.loads(self.redis.hget(key, "progress")))

        with mock.patch.object(self.m.jobs, "record_progress", spy):
            self.assertEqual(self.m.run_once("w1", threading.Event()), 0)

    def stages(self) -> list[str]:
        return list(dict.fromkeys(p["stage"] for p in self.written))

    def test_download_and_merge_are_recorded(self) -> None:
        self.run_job("https://x/progress")
        self.assertEqual(self.stages(), ["video", "audio", "merge", "finish"])
        by_stage = {p["stage"]: p for p in self.written}
        self.assertEqual(by_stage["video"], {
            "stage": "video", "percent": 50.0, "downloaded": 500, "speed": 2000, "eta": 7})
        self.assertEqual((by_stage["audio"]["percent"], by_stage["audio"]["downloaded"]), (25.0, 300))
        self.assertIn(45.0, [p["percent"] for p in self.written if p["stage"] == "merge"])
        record = self.redis.hgetall("ytdlp:jobs:completed:j")
        self.assertEqual(record["progress"], "")
        self.assertNotRegex(record["output"], r"(?m)^(DL|PP) ")

    def test_merge_without_duration_has_no_percent(self) -> None:
        self.run_job("https://x/progress-noduration")
        self.assertEqual({p["percent"] for p in self.written if p["stage"] == "merge"}, {None})

    def test_download_succeeds_when_progress_cannot_be_written(self) -> None:
        with mock.patch.object(self.m.jobs, "record_progress", side_effect=OSError("redis down")):
            self.redis.rpush("ytdlp:queue", json.dumps(
                {"id": "j", "url": "https://x/progress", "options": [], "filename": "f"}))
            self.m.run_once("w1", threading.Event())
        self.assertIn("ytdlp:jobs:completed:j", self.redis.hashes)
        self.assertTrue((Path(self.download) / "f.mp4").exists())

    def test_download_without_progress_lines(self) -> None:
        self.run_job("https://x/plain")
        self.assertEqual(self.written, [])
        self.assertIn("ytdlp:jobs:completed:j", self.redis.hashes)

    def test_nothing_is_written_to_a_record_that_has_moved(self) -> None:
        jobs = self.m.jobs
        jobs.record_progress(self.redis, "ytdlp:jobs:in_progress:gone", "w1", {"stage": "video"})
        self.redis.hset("ytdlp:jobs:in_progress:theirs", mapping={"worker_id": "w2", "progress": ""})
        jobs.record_progress(self.redis, "ytdlp:jobs:in_progress:theirs", "w1", {"stage": "video"})
        self.assertEqual(self.redis.hashes, {"ytdlp:jobs:in_progress:theirs": {"worker_id": "w2", "progress": ""}})

    def test_interrupted_job_has_no_progress(self) -> None:
        key = "ytdlp:jobs:in_progress:j"
        self.redis.hset(key, mapping={"worker_id": "w1", "progress": '{"stage": "video"}'})
        self.m.jobs.mark_interrupted(self.redis, key, consume_retry=False, reason="stop", ttl=100)
        self.assertEqual(self.redis.hget("ytdlp:jobs:failed:j", "progress"), "")

    def test_arguments_for_path_with_spaces_and_backslashes(self) -> None:
        with self.progress.Tracker(self.written.append) as tracker:
            args = tracker.args()
        option = args[args.index("--ppa") + 1]
        self.assertNotIn("\\", option)
        name, _, rest = option.partition(":")
        # yt-dlp は shlex で分ける。記号を含むパス (Windows の RUNNER~1 など) は、引用符で囲んで渡す
        words = shlex.split(rest)
        self.assertEqual((name, words[0], words[2:]), ("Merger+ffmpeg_o", "-progress", ["-stats_period", "0.5"]))
        self.assertTrue(words[1].endswith("/merge.txt"), words[1])

    def test_updates_are_limited_to_once_a_second(self) -> None:
        with mock.patch.object(self.progress, "INTERVAL", 1.0), \
                self.progress.Tracker(self.written.append) as tracker:
            end = time.monotonic() + 1.5
            done = 0
            while time.monotonic() < end:
                done += 1
                tracker.feed(f"DL downloading {done} 100000 NA NA NA 1 avc1 60 none\n")
                time.sleep(0.05)
        self.assertLessEqual(len(self.written), 2)

    def test_postprocessing_before_download_is_not_shown(self) -> None:
        with self.progress.Tracker(self.written.append) as tracker:
            self.assertTrue(tracker.feed("PP started MetadataParser\n"))
            self.assertFalse(tracker.feed("[download] Destination: a.mp4\n"))
            time.sleep(0.5)
        self.assertEqual(self.written, [])


if __name__ == "__main__":
    unittest.main()
