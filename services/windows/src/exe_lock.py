"""yt-dlp の起動と、yt-dlp・ffmpeg・deno の入れ替えが重ならないようにする印。Windows だけで動く。

入れ替えは設定画面のプロセスも、起動は常駐するプロセスが行うため、プロセスをまたぐ印を使う。
"""
from __future__ import annotations

import ctypes
import os
from contextlib import contextmanager
from ctypes import wintypes
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

NAME = r"Local\ytdlpServer-tools"
INFINITE = 0xFFFFFFFF
WAIT_TIMEOUT = 0x102
GENERIC_WRITE = 0x40000000
SHARE_ALL = 0x7
OPEN_EXISTING = 3
ERROR_SHARING_VIOLATION = 32
INVALID_HANDLE = ctypes.c_void_p(-1).value

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.restype = _k32.CreateFileW.restype = wintypes.HANDLE
_k32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
_k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
_k32.ReleaseMutex.argtypes = _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
_k32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                             wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)


@contextmanager
def exclusive(*, wait: bool = True) -> Iterator[bool]:
    """ほかが終わるまで待ってから行う。同じスレッドの中では重ねて使える。

    wait が False なら待たない。ほかが使っていれば、False を渡す。
    """
    handle = _k32.CreateMutexW(None, False, NAME)  # noqa: FBT003
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # 持ち主が異常終了したときも、ここで受け取れる
        mine = _k32.WaitForSingleObject(handle, INFINITE if wait else 0) != WAIT_TIMEOUT
        try:
            yield mine
        finally:
            if mine:
                _k32.ReleaseMutex(handle)
    finally:
        _k32.CloseHandle(handle)


def in_use(exe: str) -> bool:
    """動いている exe か。Windows は、動いている exe を書き込み用に開かせない。"""
    handle = _k32.CreateFileW(os.path.realpath(exe), GENERIC_WRITE, SHARE_ALL, None, OPEN_EXISTING, 0, None)
    if handle == INVALID_HANDLE:
        return ctypes.get_last_error() == ERROR_SHARING_VIOLATION
    _k32.CloseHandle(handle)
    return False
