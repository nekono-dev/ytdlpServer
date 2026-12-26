"""ファイルを、書きかけの内容を見せずに置き換える。"""
from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

RETRY_SECONDS = 3.0


def replace(src: Path, dst: Path) -> None:
    """src を dst に置き換える。Windows では、相手が開いている間は失敗するため、短い間だけ繰り返す。"""
    end = time.monotonic() + RETRY_SECONDS
    while True:
        try:
            src.replace(dst)
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= end:
                raise
            time.sleep(0.05)
        else:
            return


def write_private(dst: Path, data: bytes) -> None:
    """所有者だけが読めるファイル (0600) として保存する。一時ファイルに書いてから置き換える。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    staging = dst.with_name(f".{dst.name}.tmp")
    fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    staging.chmod(0o600)  # 既存の一時ファイルが残っていた場合も権限を揃える
    replace(staging, dst)
