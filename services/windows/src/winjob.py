"""子プロセスを、まとめて止められる組(ジョブオブジェクト)に入れて起動する。

このプロセスが異常終了しても、ジョブの最後のハンドルが閉じることで、組ごと止まる。
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from typing import Any

CREATE_SUSPENDED = 0x00000004
KILL_ON_JOB_CLOSE = 0x00002000
BASIC_ACCOUNTING = 1
EXTENDED_LIMIT = 9

_dll_directory_lock = threading.Lock()


class _BasicLimit(ctypes.Structure):
    _fields_ = (
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD))


class _ExtendedLimit(ctypes.Structure):
    _fields_ = (
        ("BasicLimitInformation", _BasicLimit),
        ("IoInfo", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t))


class _Accounting(ctypes.Structure):
    _fields_ = (
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD))


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
_k32.SetInformationJobObject.argtypes = (
    wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
_k32.QueryInformationJobObject.argtypes = (
    wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD)
_k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
_k32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
_k32.CloseHandle.argtypes = (wintypes.HANDLE,)
_k32.SetDllDirectoryW.argtypes = (wintypes.LPCWSTR,)
_ntdll = ctypes.WinDLL("ntdll")
_ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)


def _check(ok: object) -> None:
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())


def child_environment(extra: dict[str, str] | None = None) -> dict[str, str]:
    """子に渡す環境変数。

    このアプリも PyInstaller 製のため、その状態を示す変数を除く。残すと、同じ
    PyInstaller 製の子(yt-dlp.exe など)が、自分の状態と取り違える。
    """
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("_PYI_", "_MEIPASS"))}
    return {**env, "PYINSTALLER_RESET_ENVIRONMENT": "1", **(extra or {})}


class Job:
    """まとめて止められるプロセスの組。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._handle: int | None = _k32.CreateJobObjectW(None, None)
        _check(self._handle)
        info = _ExtendedLimit()
        info.BasicLimitInformation.LimitFlags = KILL_ON_JOB_CLOSE
        _check(_k32.SetInformationJobObject(
            self._handle, EXTENDED_LIMIT, ctypes.byref(info), ctypes.sizeof(info)))

    def popen(self, cmd: list[str], *, env: dict[str, str] | None = None,
              creationflags: int = 0, **options: Any) -> subprocess.Popen:  # noqa: ANN401
        """組に入れて起動する。組に入る前に子を作られないよう、止めた状態で作る。

        入出力は、options で指定しなければ捨てる。
        """
        options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                   "stderr": subprocess.DEVNULL, **options}
        frozen_dir = getattr(sys, "_MEIPASS", None)
        with _dll_directory_lock:
            if frozen_dir:   # DLL の検索先は子に引き継がれるため、起動の間だけ元に戻す
                _k32.SetDllDirectoryW(None)
            try:
                proc = subprocess.Popen(
                    cmd, env=child_environment(env),
                    creationflags=creationflags | CREATE_SUSPENDED, **options)
            finally:
                if frozen_dir:
                    _k32.SetDllDirectoryW(frozen_dir)
        try:
            handle = int(proc._handle)  # noqa: SLF001
            _check(_k32.AssignProcessToJobObject(self._handle, handle))
            if _ntdll.NtResumeProcess(handle) != 0:
                msg = "could not resume the process"
                raise OSError(msg)
        except BaseException:
            proc.kill()
            raise
        return proc

    def active(self) -> int:
        """動いているプロセスの数。"""
        if not self._handle:
            return 0
        info = _Accounting()
        _check(_k32.QueryInformationJobObject(
            self._handle, BASIC_ACCOUNTING, ctypes.byref(info), ctypes.sizeof(info), None))
        return info.ActiveProcesses

    def stop(self, timeout: float = 10) -> None:
        """すべて止め、終わるのを待ってから組を閉じる。何度呼んでも、別のスレッドから呼んでもよい。"""
        with self._lock:
            if not self._handle:
                return
            _k32.TerminateJobObject(self._handle, 1)
            deadline = time.monotonic() + timeout
            while self.active() and time.monotonic() < deadline:
                time.sleep(0.05)
            _k32.CloseHandle(self._handle)
            self._handle = None
