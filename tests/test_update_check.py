"""新しい版の確認と yt-dlp の更新 (update_check.py、exe_lock.py)。配布元には問い合わせない。"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT

PATHS = [str(ROOT / "services" / p) for p in ("windows/src", "worker/src", "common")]
FAKE = os.environ.get("FAKE_YTDLP", "")
GYAN = "ffmpeg version 9.0.3-essentials_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers\nbuilt with"


class Case(unittest.TestCase):
    def setUp(self) -> None:
        sys.path[:0] = PATHS
        self.addCleanup(lambda: [sys.path.remove(p) for p in PATHS])
        self.u = __import__("update_check")
        self.tmp = Path(tempfile.mkdtemp(prefix="更新 "))
        # ほかのテストが、Docker 版の動作に切り替えたものを残していることがある
        native = mock.patch.object(self.u.ytdlp_process, "WINDOWS", os.name == "nt")
        native.start()
        self.addCleanup(native.stop)


class VersionTest(Case):
    def test_versions_are_read_only_from_numbered_releases(self) -> None:
        for key, out, want in (
                ("yt_dlp", "2026.10.26\r\n", "2026.10.26"), ("yt_dlp", "2026.12.12.230815\n", "2026.12.12.230815"),
                ("yt_dlp", "usage: other\n", ""),
                ("deno", "deno 2.9.10 (stable, release, x86_64-pc-windows-msvc)\nv8 15.8\n", "2.9.10"),
                ("deno", "deno 2.9.10+abc1234 (canary, release)\n", ""),
                ("ffmpeg", GYAN, "9.0.3"), ("ffmpeg", "ffmpeg version 9.1 Copyright", "9.1"),
                ("ffmpeg", "ffmpeg version n9.0.2-7-gabcdef-20261201 Copyright", "9.0.2"),
                ("ffmpeg", "ffmpeg version 2026-12-24-git-2e805fa820-full_build-www.gyan.dev Copyright", ""),
                ("ffmpeg", "ffmpeg version N-118000-gabcdef Copyright", "")):
            with self.subTest(out=out), mock.patch.object(self.u, "_run", return_value=(0, out, "")):
                self.assertEqual(self.u.installed(key, "x"), want)
        self.assertEqual(self.u.installed("deno", str(self.tmp / "無い.exe")), "")

    def test_newer(self) -> None:
        for latest, now, want in (("2.10.0", "2.9.9", True), ("9.1", "9.1", False), ("9.1", "9.0.3", True),
                                  ("2026.12.12", "2026.12.12.230815", False), ("", "1.0", False), ("1.0", "", False)):
            with self.subTest(latest=latest, now=now):
                self.assertEqual(self.u.newer(latest, now), want)

    def test_latest_is_taken_from_each_source(self) -> None:
        with mock.patch.object(self.u.updater, "latest_tag", side_effect=["2026.12.12", "v2.9.10", "login"]) as tag, \
                mock.patch.object(self.u.urllib.request, "urlopen", return_value=io.BytesIO(b"9.1\n")):
            self.assertEqual([self.u.fetch_latest(k) for k in ("yt_dlp", "deno", "ffmpeg")], ["2026.12.12", "2.9.10", "9.1"])
            self.assertEqual([c.args[0] for c in tag.call_args_list], ["yt-dlp/yt-dlp", "denoland/deno"])
            with self.assertRaises(ValueError):
                self.u.fetch_latest("app")

    def test_app_version(self) -> None:
        with mock.patch.object(sys, "_MEIPASS", str(self.tmp), create=True):
            self.assertEqual(self.u.app_version(), "")
            for text, want in (("v1.4", "1.4"), ("", ""), ("v1.4-rc1", "")):
                (self.tmp / "version.txt").write_text(text)
                self.assertEqual(self.u.app_version(), want)


class CheckerTest(Case):
    def setUp(self) -> None:
        super().setUp()
        self.now = 1_000_000.0
        self.latest = {"yt_dlp": "2026.12.12", "ffmpeg": "9.1", "deno": "2.9.10", "app": "1.4"}
        self.have = {"yt_dlp": "2026.10.26", "ffmpeg": "", "deno": "2.9.10"}
        self.asked, self.told = [], []
        for name, new in (("fetch_latest", self.fetch), ("installed", lambda key, _: self.have[key]),
                          ("app_version", lambda: "1.3")):
            patch = mock.patch.object(self.u, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(self.u.time, "time", lambda: self.now)
        patch.start()
        self.addCleanup(patch.stop)

    def fetch(self, key: str) -> str:
        self.asked.append(key)
        if not self.latest[key]:
            raise OSError("offline")
        return self.latest[key]

    def check(self) -> list[str]:
        """知らせた文の行。毎回、起動し直したものとして確かめる。"""
        self.asked, self.told = [], []
        self.u.Checker(self.tmp, dict.fromkeys(self.have, "x"), lambda text, _: self.told.append(text)).check()
        return self.told[0].split("\n")[:-1] if self.told else []

    def test_each_version_is_told_once(self) -> None:
        self.assertEqual(self.check(), ["yt-dlp 2026.12.12（今は 2026.10.26）", "ytdlp Server 1.4（今は 1.3）"])
        self.assertEqual(self.u.read_latest(self.tmp), self.latest)
        self.assertEqual((self.check(), self.asked), ([], []), "1 日たつまで問い合わせない")
        self.now += 24 * 60 * 60
        self.assertEqual((self.check(), len(self.asked)), ([], 4), "同じ版は 1 回だけ")
        self.now += 24 * 60 * 60
        self.latest["yt_dlp"] = "2027.01.05"
        self.assertEqual(self.check(), ["yt-dlp 2027.01.05（今は 2026.10.26）"])

    def test_failed_source_is_asked_again_without_the_others(self) -> None:
        self.latest["deno"] = ""
        self.have["deno"] = "2.9.9"
        self.assertEqual(len(self.check()), 2, "ほかのものは知らせる")
        self.latest["deno"] = "2.9.10"
        self.assertEqual((self.check(), self.asked), (["deno 2.9.10（今は 2.9.9）"], ["deno"]))

    def test_broken_record_is_rebuilt(self) -> None:
        for text in ("{", "[]", '{"deno": 5}'):
            with self.subTest(text=text):
                (self.tmp / "updates.json").write_text(text)
                self.assertEqual(self.u.read_latest(self.tmp), dict.fromkeys(self.latest, ""))
                self.assertEqual(len(self.check()), 2)

    def test_message_fits_the_notification(self) -> None:
        self.have = {"yt_dlp": "2026.10.26.123456", "ffmpeg": "8.10.10", "deno": "2.10.10"}
        self.latest = {"yt_dlp": "2026.12.12.123456", "ffmpeg": "9.10.10", "deno": "2.11.10", "app": "1.10.10"}
        self.assertEqual(len(self.check()), 4)
        self.assertLessEqual(len(self.told[0]), 255)

    def test_unknown_app_version_is_not_checked(self) -> None:
        with mock.patch.object(self.u, "app_version", lambda: ""):
            self.assertEqual(len(self.check()), 1)
        self.assertNotIn("app", self.asked)


class UpdateResultTest(Case):
    def test_reason_of_failure(self) -> None:
        for result, want in (((0, "Updated", ""), ""), ((100, "", "WARNING: x\nERROR: Unable to y\n"), "Unable to y"),
                             ((1, "", ""), "途中で止まりました。"), (OSError("消えた"), "消えた")):
            effect = {"side_effect": result} if isinstance(result, OSError) else {"return_value": result}
            with self.subTest(want=want), mock.patch.object(self.u, "_run", **effect), \
                    mock.patch.object(self.u, "in_use", return_value=False):
                self.assertEqual(self.u.update_ytdlp(str(self.tmp / "yt-dlp.exe")), want)

    def test_running_exe_is_not_replaced(self) -> None:
        with mock.patch.object(self.u, "in_use", return_value=True), mock.patch.object(self.u, "_run") as run:
            self.assertEqual(self.u.update_ytdlp("x"), self.u.IN_USE)
        run.assert_not_called()


@unittest.skipUnless(sys.platform == "win32" and FAKE, "Windows と FAKE_YTDLP が要る")
class WindowsUpdateTest(Case):
    def setUp(self) -> None:
        super().setUp()
        self.exe = str(self.tmp / "yt-dlp.exe")
        shutil.copy(FAKE, self.exe)
        env = mock.patch.dict(os.environ, {"FAKE_LOG": str(self.tmp / "log.txt"), "YTDLP_PATH": self.exe})
        env.start()
        self.addCleanup(env.stop)
        self.p = self.u.ytdlp_process

    def files(self) -> list[str]:
        return sorted(p.name for p in self.tmp.iterdir())

    def test_replaced_and_old_one_is_removed(self) -> None:
        self.assertEqual(self.u.installed("yt_dlp", self.exe), "2026.10.26")
        self.assertEqual(self.u.update_ytdlp(self.exe), "")
        self.assertEqual(self.u.installed("yt_dlp", self.exe), "2026.12.12")
        self.assertEqual(self.files(), ["yt-dlp.exe", "yt-dlp.exe.updated"])

    def test_refused_by_ytdlp(self) -> None:
        (self.tmp / "yt-dlp.exe.refuse").write_text("")
        self.assertIn("package manager", self.u.update_ytdlp(self.exe))
        self.assertEqual(self.u.installed("yt_dlp", self.exe), "2026.10.26")

    def test_not_replaced_while_running(self) -> None:
        self.assertFalse(self.u.in_use(self.exe))
        proc = self.p.start([self.exe, "https://x/hang"])
        try:
            self.assertTrue(self.u.in_use(self.exe))
            self.assertEqual(self.u.update_ytdlp(self.exe), self.u.IN_USE)
        finally:
            self.p.stop(proc, 5)
            self.p.communicate(proc)
        self.assertFalse(self.u.in_use(self.exe))

    def test_start_waits_for_the_update(self) -> None:
        thread = threading.Thread(target=self.u.update_ytdlp, args=(self.exe,))
        thread.start()
        while not self.u.UPDATING.locked():
            time.sleep(0.01)
        time.sleep(0.5)
        out = self.p.run([self.exe, "-j", "https://x/1"])   # 更新には 3 秒かかる
        self.assertTrue((self.tmp / "yt-dlp.exe.updated").exists(), "更新の途中で起動した")
        self.assertEqual(json.loads(out)["id"], "v1")
        thread.join()


if __name__ == "__main__":
    unittest.main()
