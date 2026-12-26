"""二重起動の防止と、動いているアプリへの合図。Windows だけで動く。

印は Windows 全体で 1 つだけ持てる名前で作る。名前はデータの置き場ごとに変わるため、利用者ごとに 1 つになる。
"""
from __future__ import annotations

import ctypes
import hashlib
import time
from ctypes import wintypes
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

ERROR_ACCESS_DENIED = 5
ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
INFINITE = 0xFFFFFFFF
SIGNALS = ("quit", "restart")

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.restype = _k32.CreateEventW.restype = _k32.OpenEventW.restype = wintypes.HANDLE
_k32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
_k32.CreateEventW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
_k32.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
_k32.SetEvent.argtypes = _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
_k32.WaitForMultipleObjects.argtypes = (
    wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD)


class SingleInstance:
    def __init__(self, data: Path) -> None:
        key = hashlib.sha256(str(data.resolve()).lower().encode()).hexdigest()[:16]
        self._name = rf"Global\ytdlpServer-{key}"
        self._mutex: int | None = None
        self._events: list[int] = []

    def acquire(self, wait: float = 0) -> bool:
        """印を取る。ほかに動いていれば、wait 秒まで終わるのを待ってから False を返す。"""
        end = time.monotonic() + wait
        while True:
            handle = _k32.CreateMutexW(None, False, self._name)  # noqa: FBT003
            error = ctypes.get_last_error()
            if handle and error != ERROR_ALREADY_EXISTS:
                self._mutex = handle   # プロセスが終わると、Windows が閉じる
                self._events = [_k32.CreateEventW(None, False, False, f"{self._name}-{s}")  # noqa: FBT003
                                for s in SIGNALS]
                return True
            if handle:
                _k32.CloseHandle(handle)
            elif error != ERROR_ACCESS_DENIED:
                raise ctypes.WinError(error)
            if time.monotonic() >= end:
                return False
            time.sleep(0.1)

    def send(self, signal: str) -> bool:
        """動いているアプリへ、quit か restart を伝える。動いていなければ False。"""
        handle = _k32.OpenEventW(EVENT_MODIFY_STATE, False, f"{self._name}-{signal}")  # noqa: FBT003
        if not handle:
            return False
        try:
            return bool(_k32.SetEvent(handle))
        finally:
            _k32.CloseHandle(handle)

    def wait_signal(self) -> str:
        """伝えられるまで待つ。"""
        handles = (wintypes.HANDLE * len(self._events))(*self._events)
        index = _k32.WaitForMultipleObjects(len(handles), handles, False, INFINITE)  # noqa: FBT003
        if index >= len(SIGNALS):
            raise ctypes.WinError(ctypes.get_last_error())
        return SIGNALS[index]
