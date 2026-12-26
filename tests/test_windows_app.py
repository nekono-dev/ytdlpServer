"""Windows 版アプリの起動・常駐・終了。Windows だけで動く。

APP_EXE に exe のパスがあればそれを、無ければソースのまま動かす。
yt-dlp には、fake_ytdlp.py から作った exe (FAKE_YTDLP) を使う。
"""
import ctypes
import json
import os
import socket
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


@unittest.skipUnless(WINDOWS and FAKE, "Windows と FAKE_YTDLP が要る")
class AppTest(unittest.TestCase):
    def setUp(self) -> None:
        self.data = Path(tempfile.mkdtemp(prefix="アプリ "))
        self.port = free_port()
        paths = [str(ROOT / "services" / p) for p in ("windows/src", "api/src", "worker/src", "browser/src", "common")]
        self.cmd = [EXE] if EXE else [sys.executable, str(ROOT / "services/windows/src/ytdlp_server.py")]
        self.env = {**os.environ, "YTDLP_DATA_DIR": str(self.data), "YTDLP_NO_OPEN": "1",
                    "FAKE_LOG": str(self.data / "fake.log"), "PYTHONPATH": os.pathsep.join(paths)}
        self.addCleanup(self.stop_all)

    def config(self, extra: str = "", port: int | None = None, yt_dlp: str = "") -> None:
        (self.data / "config.toml").write_text(
            f"yt_dlp = '{yt_dlp or FAKE}'\ndownload_dir = '{self.data / '保存先'}'\n"
            f"port = {port or self.port}\n{extra}", encoding="utf-8")

    def launch(self, *args: str) -> subprocess.Popen:
        return subprocess.Popen([*self.cmd, *args], env=self.env)

    def send(self, signal: str) -> int:
        return subprocess.run([*self.cmd, f"--{signal}"], env=self.env, timeout=30, check=False).returncode

    def stop_all(self) -> None:
        self.send("quit")
        self.until(lambda: self.send("quit") == 1, "終わらない")
        if EXE:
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

    def test_first_run_and_wrong_settings(self) -> None:
        app = self.launch()
        self.until(lambda: "設定が必要です" in self.log(), "ひな形を作らない")
        self.assertIn("yt_dlp = ''", (self.data / "config.toml").read_text(encoding="utf-8"))
        self.assertIn("INFO: edit:", self.log())
        self.assertIsNone(app.poll(), "誤りがあっても常駐し、メニューを使える")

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

    def test_sign_out_is_not_blocked(self) -> None:
        self.config()
        app = self.launch()
        self.until(lambda: "INFO: started." in self.log(), "起動しない")
        self.until(lambda: self.tray_window(app.pid), "通知領域の窓が無い")
        window = self.tray_window(app.pid)
        user32 = ctypes.WinDLL("user32")
        user32.SendMessageW.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
        self.assertEqual(user32.SendMessageW(window, 0x0011, 0, 0), 1, "サインアウトを断っている")
        user32.SendMessageW(window, 0x0016, 1, 0)
        self.assertEqual(app.wait(20), 0)

    @staticmethod
    def tray_window(pid: int) -> int | None:
        """pystray の、通知を受ける窓。同じ種類の窓が 2 つあり、知らせに答えるほうを返す。"""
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
        # 0 を返す窓が残ると断ることになるため、すべてに尋ね、1 つでも断れば、その窓を返す
        user32.SendMessageW.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
        refused = [w for w in found if user32.SendMessageW(w, 0x0011, 0, 0) != 1]
        return (refused or found or [None])[0]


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
