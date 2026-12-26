"""新しい版の確認と、winget で入れたものの自動更新。

今の版は各コマンドから、最新の版は配布元か winget から取って比べる。確認は常駐する側だけが行い、
結果を updates.json に残す。設定画面はそれを読む。
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

import app_config
import updater
import winget

if TYPE_CHECKING:
    from collections.abc import Callable

FILE_NAME = "updates.json"
VERSION_FILE = "version.txt"   # exe を作ったときのタグ。タグから作っていなければ空
APP = "app"
NAMES = {**app_config.TOOLS, APP: "ytdlp Server"}
REPOS = {"yt_dlp": "yt-dlp/yt-dlp", "deno": "denoland/deno", APP: "nekono-dev/ytdlpServer"}
FFMPEG_URL = "https://www.gyan.dev/ffmpeg/builds/release-version"
FIRST_DELAY, INTERVAL, RETRY, BUSY_RETRY = 60, 24 * 60 * 60, 60 * 60, 10 * 60
VERSION_TIMEOUT = 60
# 番号だけの正式な版を読む。開発版などは読めず、比べない
PATTERNS = {"yt_dlp": r"(\d+(?:\.\d+)+)\s*$", "deno": r"deno (\d+(?:\.\d+)+)\s",
            "ffmpeg": r"ffmpeg version n?(\d+(?:\.\d+)+)(?=[-\s])"}
NUMBER = re.compile(r"v?(\d+(?:\.\d+)+)")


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
    """latest が now より新しいか。どちらかが番号でなければ False。"""
    latest, now = _number(latest), _number(now)
    return bool(latest and now) and [*map(int, latest.split("."))] > [*map(int, now.split("."))]


def installed(key: str, path: str) -> str:
    """exe の版。分からなければ空文字。"""
    if key == "ffmpeg" and Path(path).is_dir():   # 設定ファイルには、フォルダも書ける
        path = str(Path(path) / f"ffmpeg{winget.SUFFIX}")
    args = {"yt_dlp": ["--ignore-config", "--version"], "ffmpeg": ["-version"]}.get(key, ["--version"])
    try:
        _, out, _ = winget.run([path, *args], VERSION_TIMEOUT)
    except OSError as e:
        print(f"WARNING: could not get the version of {key}:", e)
        return ""
    found = re.match(PATTERNS[key], out)
    return found[1] if found else ""


def _recent(entry: dict, name: str) -> bool:
    """1 日以内の時刻か。時計が戻っていれば、過ぎたものとみなす。"""
    return 0 <= time.time() - entry.get(name, 0) < INTERVAL


def fetch_latest(key: str, package: str = "") -> str:
    """最新の版。winget で入れたものなら、winget にあるもの (番号でないこともある)。"""
    if package:
        return winget.latest(package)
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
    def __init__(self, data: Path, tools: Callable[[], dict[str, str]], notify: Callable[[str, str], None],
                 *, tell: bool = True, auto: bool = False) -> None:
        """tools は今の exe の場所を返す。notify は (本文, 題名) を受け取る。

        tell は新しい版を知らせるか。auto は、winget で入れたものを更新するか。
        """
        self.file, self.tools, self.notify, self.tell, self.auto = data / FILE_NAME, tools, notify, tell, auto
        self.done: dict[str, tuple] = {}   # 確かめ終えたもの。取り直すまで、exe を動かして調べ直さない

    def run(self, delay: float = FIRST_DELAY) -> None:
        """確認し続ける。戻らない。"""
        time.sleep(delay)
        while True:
            waiting = False
            try:
                waiting = self.check()
            except Exception as e:  # noqa: BLE001 (確認できなくても、ほかの動作は続ける)
                print("WARNING: could not check for updates:", repr(e))
            time.sleep(BUSY_RETRY if waiting else RETRY)

    def check(self) -> bool:
        """期限の来たものを確かめ、更新するか知らせる。使用中で更新できなかったものがあれば True。"""
        state, tools, waiting = _read(self.file), self.tools(), False
        told, updated = [], []
        for key, name in NAMES.items():
            entry, path = state[key], tools.get(key, "")
            if not (app_version() if key == APP else path):
                continue
            package = winget.package_of(path)
            self._refresh(entry, key, package)
            latest, seen = entry.get("latest", ""), (path, entry.get("at", 0))
            if not latest or self.done.get(key) == seen:
                continue
            current = app_version() if key == APP else installed(key, path)
            if self.auto and package and not winget.needs_admin(path) and self._should_update(latest, current):
                try:
                    winget.upgrade(path, tools["yt_dlp"])
                except winget.InUseError:
                    waiting = True
                    continue
                except winget.WingetError as e:
                    print(f"WARNING: could not update {name}:", e)
                now = installed(key, self.tools()[key])
                if now != current:
                    updated.append(f"{name} {now or latest}")
                    continue
            self.done[key] = seen
            if self.tell and newer(latest, current) and entry.get("notified") != latest:
                print(f"INFO: update available: {name} {current} -> {latest}")
                told.append(f"{name} {latest}（今は {current}）")
                entry["notified"] = latest
        new = self.file.with_name(f"{FILE_NAME}.new")
        new.write_text(json.dumps(state), encoding="utf-8")
        new.replace(self.file)
        if updated:
            print("INFO: updated:", "、".join(updated))
            self.notify("\n".join(updated), "更新しました")
        if told:
            self.notify("\n".join([*told, "詳しくは、メニューの「設定」を見てください。"]), "新しい版があります")
        return waiting

    @staticmethod
    def _refresh(entry: dict, key: str, package: str) -> None:
        """最新の版を取り直す。期限の前なら、入れ方が変わったときだけ。"""
        if entry.get("package", "") != package:
            entry.update(package=package, latest="", at=0)
        if _recent(entry, "at"):
            return
        try:
            entry.update(latest=fetch_latest(key, package), at=time.time())
        except (OSError, ValueError, winget.WingetError) as e:
            print(f"WARNING: could not check the latest version of {NAMES[key]}:", e)

    @staticmethod
    def _should_update(latest: str, current: str) -> bool:
        """番号で比べられないものは、1 日 1 回、winget に任せる。"""
        return newer(latest, current) or not (_number(latest) and current)
