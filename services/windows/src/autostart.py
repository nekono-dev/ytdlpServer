"""サインインしたときの自動起動の登録 (レジストリの Run)。管理者の権限は要らない。Windows だけで動く。"""
from __future__ import annotations

import contextlib
import winreg
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
# タスク マネージャーの「スタートアップ アプリ」で切った印。先頭のバイトが奇数なら無効
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
NAME = "ytdlpServer"
MARK = "autostart-registered"


class Autostart:
    """command は、登録するコマンド。data は、一度登録したことを覚えておく場所。"""

    def __init__(self, command: str, data: Path, name: str = NAME) -> None:
        self.command, self.name = command, name
        self.mark = data / MARK

    def _value(self, key: str) -> object:
        with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, self.name)[0]
        return None

    def _delete(self, key: str) -> None:
        with contextlib.suppress(FileNotFoundError), \
                winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, self.name)

    def enabled(self) -> bool:
        approved = self._value(APPROVED)
        blocked = isinstance(approved, bytes) and bool(approved) and bool(approved[0] % 2)
        return self._value(RUN) is not None and not blocked

    def enable(self) -> None:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            winreg.SetValueEx(k, self.name, 0, winreg.REG_SZ, self.command)
        self._delete(APPROVED)

    def disable(self) -> None:
        self._delete(RUN)
        self._delete(APPROVED)

    def prepare(self) -> bool:
        """正しい設定で起動したときに呼ぶ。初回だけ有効にし、以後は利用者の選択を変えない。初回なら True。"""
        if not self.mark.exists():
            self.enable()
            self.mark.touch()
            return True
        if self.enabled() and self._value(RUN) != self.command:   # exe の場所が変わった
            self.enable()
        return False
