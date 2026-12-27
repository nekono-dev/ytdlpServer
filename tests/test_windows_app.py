"""Windows 版アプリの起動・常駐・終了。Windows だけで動く。

APP_EXE に、tools/build.py で作った exe のパスを渡す。yt-dlp には、fake_ytdlp.py から作った exe (FAKE_YTDLP) を使う。
"""
import ctypes
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from helpers import ROOT

FAKE = os.environ.get("FAKE_YTDLP", "")
EXE = os.environ.get("APP_EXE", "")
WINDOWS = sys.platform == "win32"
SRC = str(ROOT / "services/windows/src")


def powershell(script: str, **env: str) -> str:
    return subprocess.run(["powershell", "-NoProfile", "-Command", script], text=True, check=True,
                          capture_output=True, env={**os.environ, **env}).stdout.strip()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(WINDOWS and EXE and FAKE, "Windows と、APP_EXE・FAKE_YTDLP が要る")
class AppTest(unittest.TestCase):
    def setUp(self) -> None:
        self.data = Path(tempfile.mkdtemp(prefix="アプリ "))
        self.port = free_port()
        self.env = {**os.environ, "YTDLP_DATA_DIR": str(self.data), "YTDLP_NO_OPEN": "1",
                    "YTDLP_APP_DIR": str(self.data),   # 配布するフォルダに、設定や動画を残さない
                    "FAKE_LOG": str(self.data / "fake.log")}
        self.addCleanup(self.stop_all)

    def config(self, extra: str = "", port: int | None = None, yt_dlp: str = "") -> None:
        (self.data / "config.toml").write_text(
            f"yt_dlp = '{yt_dlp or FAKE}'\ndownload_dir = '{self.data / '保存先'}'\n"
            f"port = {port or self.port}\n{extra}", encoding="utf-8")

    def launch(self, *args: str, exe: str = EXE) -> subprocess.Popen:
        return subprocess.Popen([exe, *args], env=self.env)

    def send(self, signal: str) -> int:
        return subprocess.run([EXE, f"--{signal}"], env=self.env, timeout=30, check=False).returncode

    def stop_all(self) -> None:
        self.send("quit")
        self.until(lambda: self.send("quit") == 1, "終わらない")
        subprocess.run(["reg", "delete", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run",
                        "/v", "ytdlpServer", "/f"], capture_output=True, check=False)

    def log(self) -> str:
        path = self.data / "logs/ytdlp-server.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def until(self, condition: object, message: str, timeout: float = 40) -> None:
        end = time.monotonic() + timeout
        while not condition():
            if time.monotonic() > end:
                self.fail(f"{message}\n{self.log()}")
            time.sleep(0.2)

    def call(self, path: str, body: dict | None = None) -> object:
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", method="GET" if body is None else "POST",
            data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=20) as r:
            text = r.read().decode()
        return json.loads(text) if path != "/" else text

    def ready(self) -> bool:
        try:
            self.call("/jobs")
        except (urllib.error.URLError, OSError):
            return False
        return True

    def statuses(self) -> list[str]:
        return [j["status"] for j in self.call("/jobs")["jobs"]]

    def fakes(self) -> str:
        return powershell("(Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($env:FAKE))"
                          " -ErrorAction SilentlyContinue | Measure-Object).Count", FAKE=FAKE)

    def test_request_is_saved_and_nothing_is_left_after_quit(self) -> None:
        self.config("retry_count = 5\n")
        app = self.launch()
        self.until(self.ready, "起動しない")
        self.assertIn("<html", self.call("/"))
        self.assertEqual(self.call("/login/session")["state"], "idle")
        self.call("/download", {"url": "https://x/1", "async": True})
        self.until(lambda: self.statuses() == ["completed"], "保存されない")
        (saved,) = (self.data / "保存先").glob("*")
        self.assertTrue(saved.name.startswith("日本語の題名 😀"), saved.name)

        # LAN に開くのは 1 つのポートだけ
        ports = powershell("Get-NetTCPConnection -State Listen | Where-Object OwningProcess -eq $env:APP |"
                           " ForEach-Object { \"$($_.LocalAddress):$($_.LocalPort)\" }", APP=str(app.pid)).split()
        self.assertEqual([p for p in ports if not p.startswith("127.")], [f"0.0.0.0:{self.port}"])

        # ダウンロード中と解析中に終えても、どちらの yt-dlp も残らない
        self.call("/download", {"url": "https://x/hang", "async": True})
        self.until(lambda: int(self.fakes()) >= 3, "解析が始まらない")
        self.assertEqual(self.send("quit"), 0)
        self.assertEqual(app.wait(40), 0)
        self.until(lambda: self.fakes() == "0", "yt-dlp が残っている", 10)
        self.assertFalse(self.ready())
        with socket.socket() as s:
            s.bind(("127.0.0.1", self.port))
        self.assertNotIn("Traceback", self.log())

        # 記録は残り、途切れた解析は理由付きの失敗になる
        self.launch()
        self.until(self.ready, "起動し直せない")
        self.assertEqual(sorted(self.statuses()), ["completed", "failed"])

    def test_killed_download_is_run_again(self) -> None:
        self.config()
        app = self.launch()
        self.until(self.ready, "起動しない")
        self.call("/download", {"url": "https://x/slowsave", "async": True})
        self.until(lambda: self.statuses() == ["in_progress"], "始まらない")
        app.kill()
        self.until(lambda: self.fakes() == "0", "yt-dlp が残っている", 10)
        self.env["FAKE_FAST"] = "1"
        self.launch()
        self.until(lambda: self.ready() and self.statuses() == ["completed"], "再び実行されない")

    def test_second_launch_and_restart(self) -> None:
        self.config()
        first = self.launch()
        self.until(self.ready, "起動しない")
        self.until((self.data / "port").exists, "ポートを書かない")
        self.assertEqual(self.launch().wait(30), 0)
        self.assertIn(f"open: http://127.0.0.1:{self.port}/", self.log())
        self.assertIsNone(first.poll())
        self.assertTrue(self.ready())

        old, self.port = self.port, free_port()
        self.config()
        self.assertEqual(self.send("restart"), 0)
        self.assertEqual(first.wait(40), 0)
        self.until(self.ready, "新しい設定で始まらない")
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", old), 2)

    def test_works_without_settings_when_ytdlp_is_beside_the_exe(self) -> None:
        """設定ファイルと保存先は exe のフォルダに作る。配布するフォルダを汚さないよう、写しで確かめる。"""
        folder = self.data / "写し"
        shutil.copytree(Path(EXE).parent, folder)
        for name in ("yt-dlp.exe", "ffmpeg.exe", "deno.exe"):
            shutil.copy(FAKE, folder / name)
        del self.env["YTDLP_APP_DIR"]
        self.port = 8080
        app = self.launch(exe=str(folder / Path(EXE).name))
        self.until(self.ready, "起動しない")
        self.assertTrue((folder / "config.toml").is_file())
        self.assertFalse((self.data / "config.toml").exists())
        self.assertNotIn("INFO: open settings", self.log(), "そのまま動くなら、設定画面を開かない")
        self.call("/download", {"url": "https://x/1", "async": True})
        self.until(lambda: self.statuses() == ["completed"], "保存されない")
        self.assertEqual(len(list((folder / "download").glob("*"))), 1)
        self.send("quit")
        self.assertEqual(app.wait(40), 0)

    def test_first_run_and_wrong_settings(self) -> None:
        app = self.launch()
        self.until(lambda: "設定が必要です" in self.log(), "ひな形を作らない")
        self.assertIn("yt_dlp = ''", (self.data / "config.toml").read_text(encoding="utf-8"))
        self.until(lambda: "INFO: open settings" in self.log(), "設定画面を開かない")
        self.assertIsNone(app.poll(), "誤りがあっても常駐し、メニューを使える")
        log = self.log()
        self.assertLess(log.index("INFO: open welcome"), log.index("INFO: open settings"), "先に SSL を使うかを尋ねる")

        self.config(yt_dlp=r"C:\none\yt-dlp.exe")
        self.send("restart")
        self.until(lambda: r"yt_dlp: ファイルがありません: C:\none\yt-dlp.exe" in self.log(), "理由が出ない")
        self.assertFalse(self.ready())

        with socket.socket() as used:
            used.bind(("0.0.0.0", self.port))
            used.listen()
            self.config()
            self.send("restart")
            self.until(lambda: f"port: {self.port} 番は" in self.log(), "ポートの理由が出ない")
        self.send("restart")
        self.until(self.ready, "直しても始まらない")
        self.assertEqual(self.log().count("INFO: open welcome"), 1, "尋ねるのは初回だけ")

    def test_ssl_opens_the_certificate_screen_once(self) -> None:
        ssl_port = free_port()
        self.config(f"ssl = true\nssl_port = {ssl_port}\n")
        self.launch()
        self.until(lambda: "INFO: open certificate" in self.log(), "証明書を入れる画面を開かない")
        self.assertNotIn("INFO: open welcome", self.log())
        self.assertEqual((self.data / "ssl-port").read_text(encoding="utf-8"), str(ssl_port))
        context = ssl.create_default_context(cafile=str(self.data / "certs/ca.pem"))
        with urllib.request.urlopen(f"https://localhost:{ssl_port}/jobs", context=context, timeout=20) as r:
            self.assertEqual(r.status, 200)
        self.assertTrue(self.ready(), "HTTP も使える")

        self.send("restart")
        self.until(lambda: self.log().count("INFO: started.") == 2, "起動し直さない")
        self.until((self.data / "ssl-port").exists, "動き始めない")
        time.sleep(1)
        self.assertEqual(self.log().count("INFO: open certificate"), 1, "自動で出すのは 1 回だけ")

    def test_missing_tools_are_asked_until_accepted(self) -> None:
        self.config()
        self.launch()
        self.until(lambda: self.log().count("INFO: open settings") == 1, "ffmpeg・deno が無いのに、設定画面を開かない")
        self.assertTrue(self.ready(), "無くても、サーバは動く")
        (self.data / "missing-accepted").write_text("deno.exe\nffmpeg.exe\n", encoding="utf-8")
        self.send("restart")
        self.until(lambda: self.log().count("INFO: started.") == 2, "起動し直さない")
        self.until((self.data / "port").exists, "動き始めない")
        time.sleep(1)
        self.assertEqual(self.log().count("INFO: open settings"), 1, "無いまま使うと決めたのに、また開く")

    def test_new_version_is_told_once(self) -> None:
        version = Path(EXE).parent / "_internal/version.txt"   # 試すための exe には、版の番号が入っていない
        self.addCleanup(version.write_bytes, version.read_bytes())
        version.write_text("v1.3", encoding="utf-8")
        latest = {"latest": "1.4", "at": time.time()}   # 配布元には問い合わせない
        old = {"latest": "2099.12.12", "at": time.time()}   # 前の版が残した記録
        (self.data / "updates.json").write_text(json.dumps({"yt_dlp": old, "app": latest}))
        self.config("check_updates = false\n")
        self.env["YTDLP_UPDATE_DELAY"] = "0.1"
        self.launch()
        self.until((self.data / "port").exists, "動き始めない")
        time.sleep(3)
        self.assertNotIn("update available", self.log(), "確認を切っているのに知らせた")
        for _ in range(2):
            self.config()
            self.send("restart")
            time.sleep(1)
            self.until((self.data / "port").exists, "起動し直さない")
            self.until(lambda: "update available: ytdlp Server 1.3 -> 1.4" in self.log(), "知らせない")
        time.sleep(3)
        self.assertEqual(self.log().count("update available"), 1, "同じ版を 2 回知らせたか、yt-dlp の版を知らせた")
        self.assertEqual(json.loads((self.data / "updates.json").read_text())["yt_dlp"], {})
        self.assertNotIn("Traceback", self.log())

    def test_settings_window_opens_once_and_closes_with_the_app(self) -> None:
        self.config()
        self.launch()
        self.until(self.ready, "起動しない")
        window = self.launch("--settings", "")
        find = ctypes.WinDLL("user32").FindWindowW
        find.argtypes, find.restype = (ctypes.c_wchar_p, ctypes.c_wchar_p), ctypes.c_void_p
        self.until(lambda: find(None, "ytdlp Server の設定"), "設定画面が出ない")
        self.until(lambda: "INFO: the address shown in the settings: http://" in self.log(), "LAN から開くアドレスが出ない")
        self.assertEqual(self.launch("--settings", "").wait(30), 0, "2 つ目は開かない")
        self.assertIsNone(window.poll())
        self.assertEqual(self.send("quit"), 0)
        self.assertEqual(window.wait(30), 0, "アプリを終えても残っている")
        self.assertNotIn("Traceback", self.log())

    def test_ssl_windows_open_once_and_close_with_the_app(self) -> None:
        self.config()
        self.launch()
        self.until(self.ready, "起動しない")
        find = ctypes.WinDLL("user32").FindWindowW
        find.argtypes, find.restype = (ctypes.c_wchar_p, ctypes.c_wchar_p), ctypes.c_void_p
        windows = []
        for flag, title in (("--welcome", "ytdlp Server へようこそ"), ("--certificate", "ytdlp Server の設定 - SSL")):
            windows.append(self.launch(flag))
            self.until(lambda title=title: find(None, title), f"{flag} の画面が出ない")
            self.assertEqual(self.launch(flag).wait(30), 0, "2 つ目は開かない")
            self.assertIsNone(windows[-1].poll())
        self.assertEqual(self.send("quit"), 0)
        for window in windows:
            self.assertEqual(window.wait(30), 0, "アプリを終えても残っている")
        self.assertNotIn("Traceback", self.log())

    def test_sign_out_is_not_blocked(self) -> None:
        self.config()
        app = self.launch()
        self.until(lambda: "INFO: started." in self.log(), "起動しない")
        self.until(lambda: self.tray_windows(app.pid), "通知領域の窓が無い")
        windows = self.tray_windows(app.pid)
        user32 = ctypes.WinDLL("user32")
        user32.SendMessageW.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
        answers = [user32.SendMessageW(w, 0x0011, 0, 0) for w in windows]
        self.assertEqual(answers, [1] * len(windows), "サインアウトを断っている")
        for w in windows:
            user32.SendMessageW(w, 0x0016, 1, 0)
        self.assertEqual(app.wait(20), 0)

    @staticmethod
    def tray_windows(pid: int) -> list[int]:
        """通知領域のアイコンが使う窓。Windows は、サインアウトをこのすべてに知らせる。"""
        user32 = ctypes.WinDLL("user32")
        found: list[int] = []

        @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
        def visit(window: int, _: object) -> int:
            owner, name = ctypes.c_ulong(), ctypes.create_unicode_buffer(256)
            user32.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(owner))
            user32.GetClassNameW(ctypes.c_void_p(window), name, 256)
            if owner.value == pid and name.value.endswith("SystemTrayIcon"):
                found.append(window)
            return 1
        user32.EnumWindows(visit, None)
        return found


@unittest.skipUnless(WINDOWS, "Windows だけで動く")
class AutostartTest(unittest.TestCase):
    def setUp(self) -> None:
        sys.path.insert(0, SRC)
        self.addCleanup(sys.path.remove, SRC)
        self.m = __import__("autostart")
        self.data = Path(tempfile.mkdtemp())
        self.a = self.make(r'"C:\app 1\ytdlp-server.exe"')
        self.addCleanup(self.a.disable)

    def make(self, command: str) -> object:
        return self.m.Autostart(command, self.data, name="ytdlpServer-test")

    def test_first_run_enables_and_choice_is_kept(self) -> None:
        self.assertFalse(self.a.enabled())
        self.assertTrue(self.a.prepare())
        self.assertTrue(self.a.enabled())
        self.a.disable()
        self.assertFalse(self.a.prepare())
        self.assertFalse(self.a.enabled(), "切った選択を戻さない")

    def test_moved_exe_is_registered_again_only_when_enabled(self) -> None:
        self.a.prepare()
        moved = self.make(r"D:\new\ytdlp-server.exe")
        moved.prepare()
        self.assertEqual(moved._value(self.m.RUN), r"D:\new\ytdlp-server.exe")
        moved.disable()
        self.a.prepare()
        self.assertIsNone(self.a._value(self.m.RUN))

    def test_choice_in_task_manager_is_respected(self) -> None:
        import winreg
        self.a.prepare()
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.m.APPROVED) as k:
            winreg.SetValueEx(k, self.a.name, 0, winreg.REG_BINARY, b"\x03" + bytes(11))
        self.assertFalse(self.a.enabled())
        self.a.prepare()
        self.assertFalse(self.a.enabled())
        self.a.enable()
        self.assertTrue(self.a.enabled())


if __name__ == "__main__":
    unittest.main()
