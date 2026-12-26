"""yt-dlp の起動と停止を、Windows の本物のプロセスで確かめる。Windows だけで動く。

FAKE_YTDLP に、fake_ytdlp.py から作った exe のパスを渡す。
"""
import importlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, FakeRedis, load_service

EXE = os.environ.get("FAKE_YTDLP", "")
SRC = str(ROOT / "services/windows/src")


def running() -> list[str]:
    """動いている偽の yt-dlp (起動部分・本体・その子) のプロセス。"""
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {Path(EXE).name}", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, check=True).stdout
    return [line for line in out.splitlines() if Path(EXE).name in line]


@unittest.skipUnless(sys.platform == "win32" and EXE, "Windows と FAKE_YTDLP が要る")
class WindowsYtdlpTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.log = self.tmp / "log.txt"
        self.dest = self.tmp / "保存先"
        env = mock.patch.dict(os.environ, {
            "YTDLP_PATH": EXE, "FFMPEG_PATH": r"C:\Tools\ffmpeg", "DENO_PATH": "", "FAKE_LOG": str(self.log)})
        env.start()
        self.addCleanup(env.stop)
        self.store = FakeRedis()
        sys.modules.pop("winjob", None)
        sys.path.insert(0, SRC)
        self.addCleanup(sys.path.remove, SRC)
        self.assertEqual(running(), [])

    def load_worker(self) -> object:
        worker = load_service("worker", tempfile.mkdtemp(), self.store, native=True)
        sys.modules["download"].SAVEDIR = self.dest
        return worker

    def until(self, condition: object, message: str) -> None:
        end = time.monotonic() + 30
        while not condition():
            if time.monotonic() > end:
                self.fail(f"{message}: {running()}")
            time.sleep(0.2)

    def add(self, url: str, **extra: str) -> None:
        self.store.rpush("ytdlp:queue", json.dumps({"id": "j", "url": url, "options": [], "filename": "f", **extra}))

    def test_probe_and_download(self) -> None:
        api = load_service("api", tempfile.mkdtemp(), self.store, native=True)
        (job,) = api.probe.probe_and_build_jobs("https://x/1", ["-f", "b"], None, None)
        self.assertEqual(job["filename"], "日本語の題名 😀", "文字化けしない")
        api.push_jobs([{**job, "savedir": "_CON"}])
        worker = self.load_worker()
        self.assertEqual(worker.run("w", threading.Event()), 0)
        self.assertEqual((self.dest / "_CON" / "日本語の題名 😀.mp4").read_text(encoding="utf-8"), "video")
        lines = [json.loads(x) for x in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x["console"] for x in lines], [False, False], "窓を出さない")
        for line in lines:
            self.assertEqual(line["args"][:5], [
                "--ignore-config", "--encoding", "utf-8", "--ffmpeg-location", r"C:\Tools\ffmpeg"])
        self.assertEqual(running(), [])

    def test_long_name_can_be_saved(self) -> None:
        self.add("https://x/1", filename="長" * 300, savedir="d" * 100)
        self.assertEqual(self.load_worker().run("w", threading.Event()), 0)
        self.assertEqual(len(list(self.store.scan_iter(match="ytdlp:jobs:completed:*"))), 1, self.store.hashes)

    def test_unreadable_output_does_not_break_the_record(self) -> None:
        self.add("https://x/broken")
        self.assertEqual(self.load_worker().run("w", threading.Event()), 0)
        self.assertIn("ERROR: 壊れた文字", self.store.hget("ytdlp:jobs:failed:j", "error"))

    def test_moved_ytdlp_is_recorded_as_failure(self) -> None:
        self.add("https://x/1")
        with mock.patch.dict(os.environ, {"YTDLP_PATH": str(self.tmp / "none.exe")}):
            self.assertEqual(self.load_worker().run("w", threading.Event()), 0)
        self.assertIn("yt-dlp が見つかりません", self.store.hget("ytdlp:jobs:failed:j", "error"))

    def test_stop_leaves_no_process(self) -> None:
        self.add("https://x/hang")
        worker, stop = self.load_worker(), threading.Event()
        thread = threading.Thread(target=worker.run, args=("w", stop))
        thread.start()
        self.until(lambda: len(running()) >= 3, "子まで起動しない")
        stop.set()
        thread.join(15)
        self.assertFalse(thread.is_alive())
        self.assertEqual(running(), [])
        self.assertEqual(self.store.hget("ytdlp:jobs:failed:j", "error_code"), "interrupted")

    def test_crash_of_parent_leaves_no_process(self) -> None:
        paths = [SRC, str(ROOT / "services/common")]
        code = (f"import sys; sys.path[:0] = {paths!r}\n"
                "import ytdlp_process as p\n"
                "p.start(p.command([], [], ['https://x/hang'])).wait()")
        parent = subprocess.Popen([sys.executable, "-c", code])
        self.addCleanup(parent.kill)
        self.until(lambda: len(running()) >= 3, "子まで起動しない")
        parent.kill()
        parent.wait()
        self.until(lambda: not running(), "親が落ちた後も残っている")

    def test_jobs_can_be_stopped_repeatedly_and_from_other_threads(self) -> None:
        winjob = importlib.import_module("winjob")
        job = winjob.Job()
        job.popen([EXE, "--child"])
        threads = [threading.Thread(target=job.stop) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(15)
        self.assertEqual((running(), job.active()), ([], 0))


if __name__ == "__main__":
    unittest.main()
