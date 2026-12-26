"""winget での導入・置き換え・更新 (winget.py) と、起動を待たせる印 (exe_lock.py)。

本物の winget を使うテストは、WINGET_TEST があるときだけ動く。PC に yt-dlp などを入れて消すため、使い捨ての環境で動かす。
"""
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
EXE = ".exe" if os.name == "nt" else ""
PACKAGE = "yt-dlp.yt-dlp"
VERSIONS = ["Found yt-dlp [yt-dlp.yt-dlp]", "Version", "----------", "2026.12.12", "2026.12.06"]


class Case(unittest.TestCase):
    def setUp(self) -> None:
        sys.path[:0] = PATHS
        self.addCleanup(lambda: [sys.path.remove(p) for p in PATHS])
        self.g = __import__("winget")
        self.p = __import__("ytdlp_process")
        self.tmp = Path(tempfile.mkdtemp(prefix="更新 "))
        # ほかのテストが、Docker 版の動作に切り替えたものを残していることがある
        native = mock.patch.object(self.p, "WINDOWS", os.name == "nt")
        native.start()
        self.addCleanup(native.stop)


class WingetTest(Case):
    def setUp(self) -> None:
        super().setUp()
        env = mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.tmp / "local"), "ProgramFiles": str(self.tmp / "all")})
        env.start()
        self.addCleanup(env.stop)
        self.calls, self.results = [], []
        for name, new in (("_winget", self.winget), ("in_use", lambda path: path == "busy")):
            patch = mock.patch.object(self.g, name, new)
            patch.start()
            self.addCleanup(patch.stop)

    def winget(self, *args: str, **_: float) -> tuple[int, list[str]]:
        self.calls.append(args)
        code, does = self.results.pop(0)
        if callable(does):
            does()
            does = []
        return code, does

    def put(self, package: str = PACKAGE, name: str = "yt-dlp", root: str = "local/Microsoft/WinGet") -> Path:
        folder = self.tmp / root / "Packages" / f"{package}_Microsoft.Winget.Source_8wekyb3d8bbwe" / "bin"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}{EXE}").write_text("")
        return folder / f"{name}{EXE}"

    def mine(self, name: str) -> Path:
        (self.tmp / f"{name}{EXE}").write_text("")
        return self.tmp / f"{name}{EXE}"

    def test_places(self) -> None:
        self.assertEqual((self.g.find("ffmpeg"), self.g.package_of(""), self.g.needs_admin("")), ("", "", False))
        other, best = self.put("Gyan.FFmpeg", "ffmpeg"), self.put("Gyan.FFmpeg.Essentials", "ffmpeg")
        self.assertEqual(self.g.find("ffmpeg"), str(best))
        self.assertEqual([self.g.package_of(str(p)) for p in (other, best, self.mine("ffmpeg"))],
                         ["Gyan.FFmpeg", "Gyan.FFmpeg.Essentials", ""])
        everyone = self.put(root="all/WinGet")
        self.assertEqual((self.g.package_of(str(everyone)), self.g.needs_admin(str(everyone)), self.g.needs_admin(str(best))),
                         (PACKAGE, True, False))

    @unittest.skipIf(os.name == "nt", "近道を作るには権限が要る")
    def test_link_is_recognized(self) -> None:
        link = self.tmp / "link"
        link.symlink_to(self.put())
        self.assertEqual(self.g.package_of(str(link)), PACKAGE)

    def test_latest(self) -> None:
        self.results = [(0, VERSIONS), (0x8A150014, ["No package found"]), (0, [])]
        self.assertEqual(self.g.latest(PACKAGE), "2026.12.12")
        for _ in range(2):
            with self.assertRaises(self.g.WingetError):
                self.g.latest(PACKAGE)

    def test_old_files_are_removed_only_after_winget_works(self) -> None:
        old, probe, other = self.mine("ffmpeg"), self.mine("ffprobe"), self.mine("ffplay")

        def works() -> None:
            self.assertTrue(old.exists())
            self.put("Gyan.FFmpeg.Essentials", "ffmpeg")
        self.results = [(1, ["だめ"]), (0, []), (0, works)]
        for reason in ("だめ", "場所が分かりません"):
            with self.assertRaisesRegex(self.g.WingetError, reason):
                self.g.install("ffmpeg", str(old), "")
            self.assertTrue(old.exists() and probe.exists(), "失敗したら消さない")
        self.assertEqual(self.g.install("ffmpeg", str(old), ""), [])
        self.assertEqual((old.exists(), probe.exists(), other.exists()), (False, False, True))
        self.assertIn("--skip-dependencies", self.calls[0])

    def test_already_installed_is_enough(self) -> None:
        self.put()
        old = self.mine("yt-dlp")
        self.results = [(0x8A150061, ["Already installed"])]
        self.assertEqual(self.g.install("yt_dlp", str(old), ""), [])
        self.assertFalse(old.exists())

    def test_undeletable_file_is_reported(self) -> None:
        self.put()
        old = self.mine("yt-dlp")
        self.results = [(0, [])]
        with mock.patch.object(self.g.Path, "unlink", side_effect=PermissionError):
            self.assertEqual(self.g.install("yt_dlp", str(old), ""), [old])

    def test_upgrade(self) -> None:
        path = str(self.put())
        self.results = [(0, []), (0x8A15002B, []), (0x8A150057, ["modified"]), (0, []), (0x8A150102, ["x"])]
        self.g.upgrade(path, "")
        with self.assertRaises(self.g.NoUpdateError):
            self.g.upgrade(path, "")
        self.g.upgrade(path, "")
        self.assertEqual(["--force" in c for c in self.calls], [False, False, False, True], "yt-dlp -U で変わったものだけ")
        with self.assertRaisesRegex(self.g.WingetError, "ほかのインストール"):
            self.g.upgrade(path, "")

    def test_upgrade_falls_back_to_install(self) -> None:
        path = str(self.put("Gyan.FFmpeg", "ffmpeg"))
        self.results = [(0x8A150014, ["No installed package"]), (0, []), *[(0x8A150014, ["No package"])] * 2]
        self.g.upgrade(path, "")
        self.assertEqual([c[:3] for c in self.calls], [(c, "--id", "Gyan.FFmpeg") for c in ("upgrade", "install")])
        with self.assertRaisesRegex(self.g.WingetError, "winget に見つかりません"):
            self.g.upgrade(path, "")
        self.assertEqual(len(self.calls), 4, "何度も繰り返さない")

    def test_uninstall(self) -> None:
        path, mine = self.put("Gyan.FFmpeg", "ffmpeg"), self.mine("ffmpeg")
        self.results = [(0x8A150057, ["modified"]), (0, path.unlink), (0, [])]
        self.g.uninstall(str(path), "")
        name = "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
        self.assertEqual([c[:3] for c in self.calls], [("uninstall", "--product-code", name)] * 2)
        self.assertEqual(["--force" in c for c in self.calls], [False, True])
        self.assertFalse({"--scope", "--skip-dependencies"} & set(self.calls[0]), "uninstall には無い指定")
        self.assertTrue(mine.exists())
        with self.assertRaisesRegex(self.g.WingetError, "残っています"):
            self.g.uninstall(str(self.put("Gyan.FFmpeg", "ffmpeg")), "")

    def test_nothing_is_done_while_in_use(self) -> None:
        for act in (lambda: self.g.upgrade(str(self.put()), "busy"), lambda: self.g.install("deno", "", "busy"),
                    lambda: self.g.uninstall(str(self.put()), "busy")):
            with self.assertRaises(self.g.InUseError):
                act()
        self.assertEqual(self.calls, [])

    def test_progress_is_left_out_of_the_output(self) -> None:
        with mock.patch.object(self.g, "executable", return_value="w"), mock.patch.object(
                self.g, "run", return_value=(-1978335189, "\r   - \r   \\ \r  ██▒▒  1 MB\r\nNo update.\r\n", "")):
            self.assertEqual(self.real("show"), (0x8A15002B, ["No update."]))

    def real(self, *args: str) -> object:
        mock.patch.stopall()
        import importlib
        return importlib.import_module("winget")._winget(*args)


@unittest.skipUnless(sys.platform == "win32" and FAKE, "Windows と FAKE_YTDLP が要る")
class LockTest(Case):
    def setUp(self) -> None:
        super().setUp()
        self.exe = str(self.tmp / "yt-dlp.exe")
        shutil.copy(FAKE, self.exe)
        env = mock.patch.dict(os.environ, {"FAKE_LOG": str(self.tmp / "log.txt")})
        env.start()
        self.addCleanup(env.stop)

    def test_running_exe_is_noticed(self) -> None:
        self.assertFalse(self.g.in_use(self.exe))
        proc = self.p.start([self.exe, "https://x/hang"])
        try:
            self.assertTrue(self.g.in_use(self.exe))
            with self.assertRaises(self.g.InUseError):
                self.g.install("deno", "", self.exe)
        finally:
            self.p.stop(proc, 5)
            self.p.communicate(proc)
        self.assertFalse(self.g.in_use(self.exe))

    def test_start_waits_and_uses_the_new_place(self) -> None:
        new, began, order = str(self.tmp / "new.exe"), threading.Event(), []

        def change(*_: str) -> int:
            began.set()
            time.sleep(2)
            shutil.move(self.exe, new)
            order.append("changed")
            return 0

        def relocate(cmd: list[str]) -> list[str]:
            order.append("start")
            return [new, *cmd[1:]]
        with mock.patch.object(self.g, "_change", change), mock.patch.object(self.p, "relocate", relocate):
            thread = threading.Thread(target=self.g.upgrade, args=(self.exe, self.exe))
            thread.start()
            began.wait(10)
            self.assertTrue(self.g.in_use(self.exe), "ほかのスレッドが入れ替えている")
            self.assertIn('"id": "v1"', self.p.run([self.exe, "-j", "https://x/1"]))
            thread.join()
        self.assertEqual(order, ["changed", "start"])


@unittest.skipUnless(os.environ.get("WINGET_TEST"), "使い捨ての Windows で、WINGET_TEST があるときだけ")
class RealWingetTest(Case):
    def version(self, key: str) -> str:
        return __import__("update_check").installed(key, self.g.find(key))

    def test_install_replace_and_upgrade(self) -> None:
        old = {}
        for key in ("yt_dlp", "ffmpeg", "deno"):
            self.assertEqual(self.g.find(key), "")
            old[key] = self.tmp / f"{key}.exe"
            shutil.copy(FAKE, old[key])
            self.assertEqual(self.g.install(key, str(old[key]), str(old["yt_dlp"])), [])
            print("REAL", key, self.g.find(key), self.version(key), self.g.latest(self.g.PACKAGES[key][0]))
            self.assertEqual(self.version(key), self.g.latest(self.g.PACKAGES[key][0]))
            self.assertFalse(old[key].exists())
        self.assertTrue(Path(self.g.find("ffmpeg")).with_name("ffprobe.exe").is_file())
        packages = sorted(p.name.split("_")[0] for p in self.g._roots()[0].iterdir())
        self.assertEqual(packages, ["DenoLand.Deno", "Gyan.FFmpeg.Essentials", PACKAGE], "ほかの ffmpeg を連れてこない")
        for key in ("yt_dlp", "deno"):
            with self.assertRaises(self.g.NoUpdateError):
                self.g.upgrade(self.g.find(key), self.g.find("yt_dlp"))

        # ffmpeg は、winget の upgrade では「入っていない」とされる。古い版が残らないことも見る
        self.g._change("install", "Gyan.FFmpeg.Essentials", "--scope", "user", "--version", "9.0.2", "--force")
        self.assertEqual(self.version("ffmpeg"), "9.0.2")
        self.g.upgrade(self.g.find("ffmpeg"), self.g.find("yt_dlp"))
        self.assertEqual(self.version("ffmpeg"), self.g.latest("Gyan.FFmpeg.Essentials"))
        self.assertEqual(len(list(self.g._roots()[0].rglob("ffmpeg.exe"))), 1)

        # 古い版を入れ直し、使用中は断ることと、-U で変わったものも更新できることを確かめる
        self.assertEqual(self.g._winget("uninstall", "--id", PACKAGE, "--exact", *self.g.QUIET)[0], 0)
        self.g._change("install", PACKAGE, "--scope", "user", "--version", "2026.12.06")
        path = self.g.find("yt_dlp")
        self.assertEqual(self.version("yt_dlp"), "2026.12.06")
        proc = self.p.start([path, "--ignore-config", "http://10.255.255.1/x"])
        time.sleep(4)
        with self.assertRaises(self.g.InUseError):
            self.g.upgrade(path, path)
        self.p.stop(proc, 5)
        self.p.communicate(proc)
        end = time.monotonic() + 20   # 止めた直後は、Windows がまだ exe を放していないことがある
        while self.g.in_use(path) and time.monotonic() < end:
            time.sleep(0.2)
        with Path(path).open("ab") as f:
            f.write(b"changed")
        self.g.upgrade(path, path)
        self.assertEqual(self.version("yt_dlp"), self.g.latest(PACKAGE))

        with self.g.idle(path):   # 設定画面と同じく、まとめて囲む
            for key in old:
                self.g.uninstall(self.g.find(key), self.g.find("yt_dlp"))
        self.assertEqual([self.g.find(key) for key in old], ["", "", ""])


if __name__ == "__main__":
    unittest.main()
