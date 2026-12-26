"""新しい版の確認と自動更新 (update_check.py)。配布元には問い合わせない。"""
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT

PATHS = [str(ROOT / "services" / p) for p in ("windows/src", "worker/src", "common")]
GYAN = "ffmpeg version 9.0.3-essentials_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers\nbuilt with"


class Case(unittest.TestCase):
    def setUp(self) -> None:
        sys.path[:0] = PATHS
        self.addCleanup(lambda: [sys.path.remove(p) for p in PATHS])
        self.u = __import__("update_check")
        self.tmp = Path(tempfile.mkdtemp(prefix="更新 "))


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
            with self.subTest(out=out), mock.patch.object(self.u.winget, "run", return_value=(0, out, "")):
                self.assertEqual(self.u.installed(key, "x"), want)
        with mock.patch.object(self.u.winget, "run", side_effect=FileNotFoundError):
            self.assertEqual(self.u.installed("deno", "無い.exe"), "")

    def test_newer(self) -> None:
        for latest, now, want in (("2.10.0", "2.9.9", True), ("9.1", "9.1", False), ("9.1", "9.0.3", True),
                                  ("2026.12.12", "2026.12.12.230815", False), ("N-1-gabc", "9.1", False), ("", "1.0", False), ("1.0", "", False)):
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
        self.packages, self.asked, self.told, self.upgraded = {}, [], [], []
        for target, name, new in (
                (self.u, "fetch_latest", self.fetch), (self.u, "installed", lambda key, _: self.have[key]),
                (self.u, "app_version", lambda: "1.3"), (self.u.time, "time", lambda: self.now),
                (self.u.winget, "package_of", lambda path: self.packages.get(path, "")),
                (self.u.winget, "needs_admin", lambda path: path == "admin"), (self.u.winget, "upgrade", self.upgrade)):
            patch = mock.patch.object(target, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.result = None

    def fetch(self, key: str, package: str) -> str:
        self.asked.append((key, package) if package else key)
        if not self.latest[key]:
            raise OSError("offline")
        return self.latest[key]

    def upgrade(self, path: str, running: str) -> None:
        self.upgraded.append(path)
        self.assertEqual(running, "yt_dlp")
        if self.result:
            raise self.result
        self.have[path] = self.latest[path]

    def check(self, **options: bool) -> list[str]:
        """知らせた文の行。毎回、起動し直したものとして確かめる。"""
        self.asked, self.told, self.upgraded = [], [], []
        checker = self.u.Checker(self.tmp, lambda: {k: k for k in self.have}, lambda text, _: self.told.append(text), **options)
        self.waiting = checker.check()
        return self.told[-1].split("\n")[:-1] if self.told else []

    def test_each_version_is_told_once(self) -> None:
        self.assertEqual(self.check(), ["yt-dlp 2026.12.12（今は 2026.10.26）", "ytdlp Server 1.4（今は 1.3）"])
        self.assertEqual(self.u.read_latest(self.tmp), self.latest)
        self.assertEqual((self.check(), self.asked), ([], []), "1 日たつまで問い合わせない")
        self.now += 24 * 60 * 60
        self.assertEqual((self.check(), len(self.asked)), ([], 4), "同じ版は 1 回だけ")
        self.now += 24 * 60 * 60
        self.latest["yt_dlp"] = "2027.01.05"
        self.assertEqual(self.check(), ["yt-dlp 2027.01.05（今は 2026.10.26）"])

    def test_only_winget_ones_are_updated_automatically(self) -> None:
        self.have["deno"] = "2.9.9"
        self.packages = {"yt_dlp": "yt-dlp.yt-dlp"}
        self.assertEqual(self.check(auto=True), ["deno 2.9.10（今は 2.9.9）", "ytdlp Server 1.4（今は 1.3）"])
        self.assertEqual((self.upgraded, self.told[0]), (["yt_dlp"], "yt-dlp 2026.12.12"))
        self.assertIn(("yt_dlp", "yt-dlp.yt-dlp"), self.asked, "winget にある版と比べる")
        self.check(auto=True)
        self.assertEqual((self.upgraded, self.told), ([], []))

    def test_not_updated_unless_chosen_or_without_admin(self) -> None:
        self.packages = {"yt_dlp": "yt-dlp.yt-dlp"}
        self.assertEqual((len(self.check()), self.upgraded), (2, []))
        with mock.patch.object(self.u.winget, "needs_admin", return_value=True):
            self.check(auto=True)
        self.assertEqual(self.upgraded, [])

    def test_waits_while_in_use_and_tells_when_it_fails(self) -> None:
        self.packages = {"yt_dlp": "yt-dlp.yt-dlp"}
        self.result = self.u.winget.InUseError("x")
        self.assertEqual((self.check(auto=True), self.waiting), (["ytdlp Server 1.4（今は 1.3）"], True))
        self.result = self.u.winget.WingetError("x")
        self.assertEqual((self.check(auto=True), self.waiting), (["yt-dlp 2026.12.12（今は 2026.10.26）"], False))

    def test_unnumbered_winget_version_is_left_to_winget_once_a_day(self) -> None:
        self.packages, self.latest["ffmpeg"] = {"ffmpeg": "yt-dlp.FFmpeg"}, "N-129398-gbfce5ca571-20261129"
        self.result = self.u.winget.NoUpdateError("x")
        told = []
        checker = self.u.Checker(self.tmp, lambda: {k: k for k in self.have}, lambda *a: told.append(a), tell=False, auto=True)
        checker.check()
        checker.check()
        self.assertEqual((self.upgraded, told), (["ffmpeg"], []))
        self.now += 24 * 60 * 60
        checker.check()
        self.assertEqual(self.upgraded, ["ffmpeg"] * 2)

    def test_source_is_asked_again_when_moved_to_winget(self) -> None:
        self.check()
        self.packages = {"yt_dlp": "yt-dlp.yt-dlp"}
        self.check()
        self.assertEqual(self.asked, [("yt_dlp", "yt-dlp.yt-dlp")])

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


if __name__ == "__main__":
    unittest.main()
