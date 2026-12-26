"""Windows 版のログイン用ブラウザ。PC に入っている Chrome か Edge を使う。

画面の配信・入力・cookie の回収は Docker 版(services/browser)と同じものを使い、
起動と停止だけを差し替える。
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import socket
import time
import winreg
from pathlib import Path
from typing import Any

from browser import ChromiumBrowser
from touch_to_mouse import TouchToMouse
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

    # 操作画面にそのまま出る文。英語の対訳は services/web/src/en.js
    user_message = "ブラウザが見つかりません。Chrome か Edge を入れるか、設定ファイルの browser に場所を書いてください。"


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


def free_port() -> int:
    """PC の中だけで使う、空いているポート。"""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def browser_args(exe: str, profile_dir: str, port: int) -> list[str]:
    """ブラウザの起動コマンド。

    --no-sandbox や描画の指定は、コンテナの制約のためのものなので使わない。
    言語も、PC の設定のままの方が、ほかの情報と食い違わない。
    """
    return [
        exe, f"--user-data-dir={profile_dir}",
        # 番号は 0(ブラウザに選ばせる)にしない。0 は自動操作の印とみなされ、
        # navigator.webdriver が true になって、人が操作していてもログインを断られる
        f"--remote-debugging-port={port}", "--remote-debugging-address=127.0.0.1",
        "--no-first-run", "--no-default-browser-check", *KEEP_RENDERING,
        "--window-size=1280,1000", "about:blank",
    ]


class WindowsBrowser(ChromiumBrowser):
    """Chrome か Edge 1 つ。停止は、子も含めて組ごと行う。

    スマートフォンから使うときも、PC のブラウザのまま動かす。Docker 版のように
    スマートフォンを名乗ると、実際の動きと食い違い、サイトにログインを断られる。
    表示の幅は端末に合わせるので、多くのサイトは狭い画面用の配置になる。
    """

    def __init__(self, *, mobile: bool) -> None:  # noqa: ARG002
        super().__init__(mobile=False)
        self.job: Job | None = None
        self.port: int | None = None
        self.touch = TouchToMouse()

    async def handle_input(self, m: dict, client: Any) -> None:  # noqa: ANN401
        if m.get("type") != "touch":
            await super().handle_input(m, client)
            return
        for converted in self.touch.convert(m):
            if converted["type"] == "wait":
                await asyncio.sleep(converted["seconds"])
            else:
                await super().handle_input(converted, client)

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
            browser_args(exe, self.profile_dir, self.port),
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
