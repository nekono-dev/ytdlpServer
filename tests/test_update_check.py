"""新しい版の確認と自動更新 (update_check.py)。配布元には問い合わせない。"""
import json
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
        with mock.patch.object(self.u.updater, "latest_tag", side_effect=["v1.4", "login"]) as tag, \
                mock.patch.object(self.u.winget, "latest", return_value="9.1") as shown:
            self.assertEqual([self.u.fetch_latest(), self.u.fetch_latest("Gyan.FFmpeg")], ["1.4", "9.1"])
            tag.assert_called_once_with("nekono-dev/ytdlpServer")
            shown.assert_called_once_with("Gyan.FFmpeg")
            with self.assertRaises(ValueError):
                self.u.fetch_latest()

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
        self.have = {"yt_dlp": "2026.10.26", "ffmpeg": "", "deno": "2.9.9"}
        self.packages, self.asked, self.told, self.upgraded = {}, [], [], []
        for target, name, new in (
                (self.u, "fetch_latest", self.fetch), (self.u, "installed", lambda key, _: self.have[key]),
                (self.u, "app_version", lambda: "1.3"), (self.u.time, "time", lambda: self.now),
                (self.u.winget, "package_of", lambda path: self.packages.get(path, "")),
                (self.u.winget, "needs_admin", lambda _: False), (self.u.winget, "upgrade", self.upgrade)):
            patch = mock.patch.object(target, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.result = None

    def fetch(self, package: str) -> str:
        self.asked.append(package or "app")
        key = next((k for k, v in self.packages.items() if v == package), "app")
        if not self.latest[key]:
            raise OSError("offline")
        return self.latest[key]

    def upgrade(self, path: str, running: str) -> None:
        self.upgraded.append(path)
        self.assertEqual(running, "yt_dlp")
        if self.result:
            raise self.result
        self.have[path] = self.latest[path]

    def checker(self, **options: bool) -> object:
        return self.u.Checker(self.tmp, lambda: {k: k for k in self.have},
                              lambda text, title: self.told.append((title, text.split("\n")[0])), **options)

    def check(self, **options: bool) -> list[tuple[str, str]]:
        """知らせた題名と、文の 1 行目。毎回、起動し直したものとして確かめる。"""
        self.asked, self.told, self.upgraded = [], [], []
        self.waiting = self.checker(**options).check()
        return self.told

    APP = ("新しい版があります", "ytdlp Server 1.4（今は 1.3）")

    def test_each_version_of_the_app_is_told_once(self) -> None:
        self.assertEqual((self.check(), self.asked), ([self.APP], ["app"]), "winget 以外で入れたものは問い合わせない")
        self.assertEqual(self.u.read_latest(self.tmp), {**dict.fromkeys(self.have, ""), "app": "1.4"})
        self.assertEqual((self.check(), self.asked), ([], []), "1 日たつまで問い合わせない")
        self.now += 24 * 60 * 60
        self.assertEqual((self.check(), self.asked), ([], ["app"]), "同じ版は 1 回だけ")
        self.now += 24 * 60 * 60
        self.latest["app"] = "1.5"
        self.assertEqual(self.check(), [("新しい版があります", "ytdlp Server 1.5（今は 1.3）")])

    def test_winget_ones_are_recorded_but_not_told(self) -> None:
        self.packages = {"yt_dlp": "yt-dlp.yt-dlp"}
        self.assertEqual((self.check(tell=False), self.asked, self.upgraded), ([], ["yt-dlp.yt-dlp"], []), "切っていれば、本体は問い合わせない")
        self.assertEqual(self.u.read_latest(self.tmp)["yt_dlp"], "2026.12.12")
        self.packages = {}
        self.check(tell=False)
        self.assertEqual((self.u.read_latest(self.tmp)["yt_dlp"], self.asked), ("", []))

    def test_record_of_the_previous_version_is_removed(self) -> None:
        old = {"latest": "9.9", "at": self.now, "package": "", "notified": "9.9"}
        (self.tmp / "updates.json").write_text(json.dumps(dict.fromkeys(self.latest, old)))
        self.check()
        self.assertEqual(json.loads((self.tmp / "updates.json").read_text()), {**{key: {} for key in self.have}, "app": old})

    def test_only_winget_ones_are_updated_automatically(self) -> None:
        self.packages = {"yt_dlp": "yt-dlp.yt-dlp"}
        self.assertEqual(self.check(auto=True), [("更新しました", "yt-dlp 2026.12.12"), self.APP])
        self.assertEqual(self.upgraded, ["yt_dlp"])
        self.check(auto=True)
        self.assertEqual((self.upgraded, self.told), ([], []))

    def test_not_updated_without_admin(self) -> None:
        self.packages = {"yt_dlp": "yt-dlp.yt-dlp"}
        with mock.patch.object(self.u.winget, "needs_admin", return_value=True):
            self.check(auto=True)
        self.assertEqual((self.upgraded, self.told), ([], [self.APP]))

    def test_waits_while_in_use_and_only_logs_a_failure(self) -> None:
        self.packages = {"yt_dlp": "yt-dlp.yt-dlp"}
        self.result = self.u.winget.InUseError("x")
        self.assertEqual((self.check(auto=True), self.waiting), ([self.APP], True))
        self.result = self.u.winget.WingetError("理由")
        self.told, self.upgraded, checker = [], [], self.checker(auto=True)
        with mock.patch("builtins.print") as log:
            self.assertEqual((checker.check(), checker.check()), (False, False))
        self.assertEqual((self.told, self.upgraded), ([], ["yt_dlp"]), "知らせず、次は 1 日後に試す")
        self.assertIn("理由", str(log.call_args_list))
        self.assertEqual(self.u.read_latest(self.tmp)["yt_dlp"], "2026.12.12", "設定画面には出す")

    def test_unnumbered_winget_version_is_left_to_winget_once_a_day(self) -> None:
        self.packages, self.latest["ffmpeg"] = {"ffmpeg": "yt-dlp.FFmpeg"}, "N-129398-gbfce5ca571-20261129"
        self.result = self.u.winget.NoUpdateError("x")
        checker = self.checker(tell=False, auto=True)
        checker.check()
        checker.check()
        self.assertEqual((self.upgraded, self.told), (["ffmpeg"], []))
        self.now += 24 * 60 * 60
        checker.check()
        self.assertEqual(self.upgraded, ["ffmpeg"] * 2)

    def test_failed_source_is_asked_again_without_the_others(self) -> None:
        self.packages, self.latest["app"] = {"yt_dlp": "yt-dlp.yt-dlp"}, ""
        self.assertEqual((self.check(), self.asked), ([], ["yt-dlp.yt-dlp", "app"]))
        self.latest["app"] = "1.4"
        self.assertEqual((self.check(), self.asked), ([self.APP], ["app"]))

    def test_broken_record_is_rebuilt(self) -> None:
        for text in ("{", "[]", '{"app": 5}'):
            with self.subTest(text=text):
                (self.tmp / "updates.json").write_text(text)
                self.assertEqual(self.u.read_latest(self.tmp), dict.fromkeys(self.latest, ""))
                self.assertEqual(self.check(), [self.APP])

    def test_unknown_app_version_is_not_checked(self) -> None:
        with mock.patch.object(self.u, "app_version", lambda: ""):
            self.assertEqual((self.check(), self.asked), ([], []))


if __name__ == "__main__":
    unittest.main()
