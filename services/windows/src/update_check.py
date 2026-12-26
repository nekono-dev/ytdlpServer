"""新しい版の確認と、yt-dlp の更新。

今の版は各コマンドから、最新の版は配布元から取って比べる。確認は常駐する側だけが行い、
結果を updates.json に残す。設定画面はそれを読む。
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

import app_config
import updater
import ytdlp_process

if TYPE_CHECKING:
    from collections.abc import Callable

FILE_NAME = "updates.json"
VERSION_FILE = "version.txt"   # exe を作ったときのタグ。タグから作っていなければ空
APP = "app"
NAMES = {**app_config.TOOLS, APP: "ytdlp Server"}
REPOS = {"yt_dlp": "yt-dlp/yt-dlp", "deno": "denoland/deno", APP: "nekono-dev/ytdlpServer"}
FFMPEG_URL = "https://www.gyan.dev/ffmpeg/builds/release-version"
FIRST_DELAY, INTERVAL, RETRY = 60, 24 * 60 * 60, 60 * 60
VERSION_TIMEOUT, UPDATE_TIMEOUT = 60, 600
# 番号だけの正式な版を読む。開発版などは読めず、比べない
PATTERNS = {"yt_dlp": r"(\d+(?:\.\d+)+)\s*$", "deno": r"deno (\d+(?:\.\d+)+)\s",
            "ffmpeg": r"ffmpeg version n?(\d+(?:\.\d+)+)(?=[-\s])"}
NUMBER = re.compile(r"v?(\d+(?:\.\d+)+)")
IN_USE = "使用中です。ダウンロードが終わってから、もう一度押してください。"
UPDATING = threading.Lock()   # 更新の間、持つ。途中でプロセスを終えないため


def _number(text: str) -> str:
    found = NUMBER.fullmatch(text.strip())
    return found[1] if found else ""


def app_version() -> str:
    """このアプリの版。分からなければ空文字。"""
    try:
        return _number((Path(getattr(sys, "_MEIPASS", "")) / VERSION_FILE).read_text(encoding="utf-8"))
    except OSError:
        return ""


def newer(latest: str, now: str) -> bool:
    """latest が now より新しいか。どちらかが分からなければ False。"""
    return bool(latest and now) and [*map(int, latest.split("."))] > [*map(int, now.split("."))]


def _run(cmd: list[str], timeout: float) -> tuple[int, str, str]:
    proc = ytdlp_process.start(cmd)
    timer = threading.Timer(timeout, ytdlp_process.stop, (proc, 5))
    timer.start()
    try:
        out, err = ytdlp_process.communicate(proc)
    finally:
        timer.cancel()
    return proc.returncode, out or "", err or ""


def installed(key: str, path: str) -> str:
    """exe の版。分からなければ空文字。"""
    if key == "ffmpeg" and Path(path).is_dir():   # 設定ファイルには、フォルダも書ける
        path = str(Path(path) / f"ffmpeg{'.exe' if os.name == 'nt' else ''}")
    args = {"yt_dlp": ["--ignore-config", "--version"], "ffmpeg": ["-version"]}.get(key, ["--version"])
    try:
        _, out, _ = _run([path, *args], VERSION_TIMEOUT)
    except OSError as e:
        print(f"WARNING: could not get the version of {key}:", e)
        return ""
    found = re.match(PATTERNS[key], out)
    return found[1] if found else ""


def fetch_latest(key: str) -> str:
    """配布元にある最新の版。"""
    if key in REPOS:
        text = updater.latest_tag(REPOS[key])
    else:
        with urllib.request.urlopen(FFMPEG_URL, timeout=updater.RELEASE_TIMEOUT) as r:
            text = r.read(100).decode("utf-8", "replace")
    if not (version := _number(text)):
        msg = f"unexpected version: {text[:100]!r}"
        raise ValueError(msg)
    return version


def _read(file: Path) -> dict[str, dict]:
    try:
        found = json.loads(file.read_text(encoding="utf-8"))
        return {key: dict(found.get(key, {})) for key in NAMES}
    except (OSError, ValueError, TypeError, AttributeError):   # 無いか、壊れている。確認し直せば作られる
        return {key: {} for key in NAMES}


def read_latest(data: Path) -> dict[str, str]:
    """最後に確認した、最新の版。"""
    return {key: _number(str(entry.get("latest", ""))) for key, entry in _read(data / FILE_NAME).items()}


class Checker:
    def __init__(self, data: Path, tools: dict[str, str], notify: Callable[[str, str], None]) -> None:
        """tools は exe の場所。notify は (本文, 題名) を受け取る。"""
        self.file, self.tools, self.notify = data / FILE_NAME, tools, notify

    def run(self, delay: float = FIRST_DELAY) -> None:
        """確認し続ける。戻らない。"""
        time.sleep(delay)
        while True:
            try:
                self.check()
            except Exception as e:  # noqa: BLE001 (確認できなくても、ほかの動作は続ける)
                print("WARNING: could not check for updates:", repr(e))
            time.sleep(RETRY)

    def check(self) -> None:
        """期限の来たものを配布元に確かめ、まだ知らせていない新しい版を知らせる。"""
        state, now, lines = _read(self.file), time.time(), []
        for key, name in NAMES.items():
            entry = state[key]
            if key == APP and not app_version():
                continue
            if not 0 <= now - entry.get("at", 0) < INTERVAL:
                try:
                    entry.update(latest=fetch_latest(key), at=now)
                except (OSError, ValueError) as e:
                    print(f"WARNING: could not check the latest version of {name}:", e)
            latest = entry.get("latest", "")
            if not latest or entry.get("notified") == latest:
                continue
            current = self._current(key)
            if newer(latest, current):
                print(f"INFO: update available: {name} {current} -> {latest}")
                lines.append(f"{name} {latest}（今は {current}）")
                entry["notified"] = latest
        new = self.file.with_name(f"{FILE_NAME}.new")
        new.write_text(json.dumps(state), encoding="utf-8")
        new.replace(self.file)
        if lines:
            self.notify("\n".join([*lines, "メニューの「設定」で、入手先の確認と yt-dlp の更新ができます。"]),
                        "新しい版があります")

    def _current(self, key: str) -> str:
        if key == APP:
            return app_version()
        return installed(key, self.tools[key]) if self.tools.get(key) else ""


def in_use(path: str) -> bool:
    """動いている exe か。"""
    if os.name != "nt":
        return False
    import exe_lock  # noqa: PLC0415 (Windows でしか読み込めない)
    return exe_lock.in_use(path)


def update_ytdlp(path: str) -> str:
    """yt-dlp 自身に更新させる。できなかった理由を返す。できたら空文字。"""
    with UPDATING, ytdlp_process.exclusive(path):   # この間に頼まれたダウンロードは、起動の手前で待つ
        if in_use(path):
            return IN_USE
        print("INFO: updating yt-dlp:", path)
        try:
            code, out, err = _run([path, "--ignore-config", "--encoding", "utf-8", "-U"], UPDATE_TIMEOUT)
        except OSError as e:
            code, out, err = 1, "", str(e)
        print("INFO: yt-dlp -U:", code, out.strip().replace("\n", " / "), err.strip().replace("\n", " / "))
        if code:
            lines = err.strip().splitlines()
            return lines[-1].removeprefix("ERROR: ") if lines else "途中で止まりました。"
        _remove_old(Path(f"{os.path.realpath(path)}.old"))
        return ""


def _remove_old(old: Path) -> None:
    """yt-dlp が残す、前の版を消す。yt-dlp も後で消そうとするが、組ごと止めているため行われない。"""
    for _ in range(20):
        try:
            old.unlink(missing_ok=True)
        except OSError:   # 終わった直後は、まだ Windows が離していないことがある
            time.sleep(0.25)
        else:
            return
    print("WARNING: could not remove:", old)   # 次の更新のときに、yt-dlp が消す
