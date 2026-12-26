"""Windows 版のログイン用ブラウザ。PC に入っている Chrome か Edge を使う。

画面の配信・入力・cookie の回収は Docker 版(services/browser)と同じものを使い、
起動と停止だけを差し替える。
"""
from __future__ import annotations

import asyncio
import contextlib
import ctypes
import os
import shutil
import socket
import time
import winreg
from ctypes import wintypes
from pathlib import Path

from browser import ChromiumBrowser, mobile_ua
from winjob import Job

APP_PATHS = r"Software\Microsoft\Windows\CurrentVersion\App Paths"
# 探す順。Edge は、新しい利用者データでも Windows のアカウントで自動的に
# サインインすることがあるため、Chrome を先にする
BROWSERS = (
    ("chrome.exe", r"Google\Chrome\Application\chrome.exe"),
    ("msedge.exe", r"Microsoft\Edge\Application\msedge.exe"),
)
# 隠れた窓やロック中でも、描画を続けさせる
KEEP_RENDERING = (
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--disable-background-timer-throttling",
    "--disable-features=CalculateNativeWinOcclusion",
)


class BrowserNotFoundError(RuntimeError):
    """使えるブラウザが無い。"""


def data_dir() -> Path:
    """アプリのデータの置き場。"""
    return Path(os.environ["YTDLP_DATA_DIR"])


def profile_root() -> Path:
    """ログイン用ブラウザの、一時的な利用者データの置き場。"""
    return data_dir() / "browser-tmp"


def remove_leftovers() -> None:
    """異常終了で残った利用者データを消す。ほかに動いていないことを確かめてから呼ぶ。"""
    shutil.rmtree(profile_root(), ignore_errors=True)


def _registered(exe: str) -> str | None:
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        with contextlib.suppress(OSError), winreg.OpenKey(root, rf"{APP_PATHS}\{exe}") as key:
            value = os.path.expandvars(str(winreg.QueryValueEx(key, "")[0])).strip('"')
            if Path(value).is_file():
                return value
    return None


def find_browser(configured: str = "") -> str:
    """使うブラウザの exe。設定があればそれだけを見る。"""
    if configured:
        if Path(configured).is_file():
            return configured
        msg = f"browser not found: {configured}"
        raise BrowserNotFoundError(msg)
    for exe, relative in BROWSERS:
        found = _registered(exe)
        if found:
            return found
        for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            path = Path(os.environ.get(base) or ".") / relative
            if path.is_absolute() and path.is_file():
                return str(path)
    msg = "Chrome or Edge is not installed"
    raise BrowserNotFoundError(msg)


def major_version(exe: str) -> str:
    """exe のファイルの版の、最初の数字。分からなければ Docker 版と同じ仮の値。"""
    version = ctypes.WinDLL("version")
    size = version.GetFileVersionInfoSizeW(exe, None)
    data = ctypes.create_string_buffer(size or 1)
    value, length = ctypes.c_void_p(), wintypes.UINT()
    if (size and version.GetFileVersionInfoW(exe, 0, size, data)
            and version.VerQueryValueW(data, "\\", ctypes.byref(value), ctypes.byref(length))):
        # VS_FIXEDFILEINFO の 3 つ目(dwFileVersionMS)の上位 16 ビット
        fixed = ctypes.cast(value, ctypes.POINTER(wintypes.DWORD))
        return str(fixed[2] >> 16)
    return "140"


def free_port() -> int:
    """PC の中だけで使う、空いているポート。"""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def browser_args(exe: str, profile_dir: str, port: int, *, mobile: bool) -> list[str]:
    """ブラウザの起動コマンド。

    --no-sandbox や描画の指定は、コンテナの制約のためのものなので使わない。
    言語も、PC の設定のままの方が、ほかの情報と食い違わない。
    """
    args = [
        exe, f"--user-data-dir={profile_dir}",
        # 番号は 0(ブラウザに選ばせる)にしない。0 は自動操作の印とみなされ、
        # navigator.webdriver が true になって、人が操作していてもログインを断られる
        f"--remote-debugging-port={port}", "--remote-debugging-address=127.0.0.1",
        "--no-first-run", "--no-default-browser-check", *KEEP_RENDERING,
        "--window-size=1280,1000",
    ]
    if mobile:
        args.append(f"--user-agent={mobile_ua(major_version(exe))}")
    return [*args, "about:blank"]


class WindowsBrowser(ChromiumBrowser):
    """Chrome か Edge 1 つ。停止は、子も含めて組ごと行う。"""

    def __init__(self, *, mobile: bool) -> None:
        super().__init__(mobile=mobile)
        self.job: Job | None = None
        self.port: int | None = None

    @staticmethod
    def _profile_root() -> str:
        root = profile_root()
        root.mkdir(parents=True, exist_ok=True)
        return str(root)

    async def _launch(self) -> None:
        await asyncio.to_thread(self._start_process)

    def _start_process(self) -> None:
        exe = find_browser(os.environ.get("BROWSER_PATH", ""))
        # 一時ファイルも利用者データの中へ置き、終了時にまとめて消す
        tmp = Path(self.profile_dir) / "tmp"
        tmp.mkdir(exist_ok=True)
        self.job = Job()
        self.port = free_port()
        self.procs.append(self.job.popen(
            browser_args(exe, self.profile_dir, self.port, mobile=self.mobile),
            env={"TEMP": str(tmp), "TMP": str(tmp)}))
        print("INFO: browser started:", exe)

    def _debug_port(self) -> int | None:
        return self.port

    async def _kill(self) -> None:
        if self.job:
            await asyncio.to_thread(self.job.stop)
            self.job = None
        for proc in self.procs:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(proc.wait, 5)
        # 止めた直後は、ファイルがまだ開かれていることがある
        await asyncio.to_thread(time.sleep, 0.2)
