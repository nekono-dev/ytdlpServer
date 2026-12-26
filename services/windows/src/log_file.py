"""print の出力を、大きさに上限のあるログファイルへ書く。exe には、出力先の画面が無い。"""
from __future__ import annotations

import io
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

FILE_NAME = "ytdlp-server.log"
MAX_BYTES = 5 * 1024 * 1024
FILES = 5
MAX_LINE = 4000


class LogFile(io.TextIOBase):
    """1 行ごとに時刻を付けて書く。上限を超えたら番号を付けて残し、古いものから消す。"""

    encoding = "utf-8"

    def __init__(self, folder: Path, max_bytes: int = MAX_BYTES, files: int = FILES) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / FILE_NAME
        self.max_bytes, self.files = max_bytes, files
        self._lock = threading.RLock()
        self._part = threading.local()   # 改行がまだ来ていない分。スレッドの出力が混ざらないよう分ける

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        *lines, rest = (getattr(self._part, "text", "") + text).split("\n")
        self._part.text = rest
        if lines:
            now = time.strftime("%Y-%m-%d %H:%M:%S ")
            self._append("".join(f"{now}{line[:MAX_LINE]}\n" for line in lines).encode("utf-8", "replace"))
        return len(text)

    def _append(self, data: bytes) -> None:
        with self._lock:
            try:
                if self.path.exists() and self.path.stat().st_size + len(data) > self.max_bytes:
                    self._rotate()
                with self.path.open("ab") as f:
                    f.write(data)
            except OSError:   # ディスクが一杯、ほかのアプリが開いているなど。ログのために本体を止めない
                pass

    def _rotate(self) -> None:
        def numbered(n: int) -> Path:
            return self.path.with_name(f"{self.path.name}.{n}") if n else self.path

        numbered(self.files - 1).unlink(missing_ok=True)
        for n in range(self.files - 2, -1, -1):
            if numbered(n).exists():
                numbered(n).replace(numbered(n + 1))
