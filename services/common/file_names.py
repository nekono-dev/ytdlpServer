"""Windows で使える名前に直す。Linux では何も変えない。"""
from __future__ import annotations

import os
import re

WINDOWS = os.name == "nt"
# フォルダを含めた長さの上限。末尾の終端の 1 文字を除いた数
MAX_PATH = 259
MAX_COMPONENT = 255
# 連番と、yt-dlp が付ける拡張子や途中のファイルの印 ("名前 (12).f251-drc.webm.part-Frag1234.part") の分
SUFFIX_ROOM = 55
MAX_FOLDER = 100
MIN_NAME = 8
CONTROL = re.compile(r"[\x00-\x1f]")
# 拡張子が付いていても使えない ("CON.mp4" など)
RESERVED = re.compile(r"(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(COM|LPT)[0-9¹²³])\s*(\.|$)", re.IGNORECASE)


class NameTooLongError(ValueError):
    """フォルダの名前が長く、ファイルの名前を付けられない。"""


def _cut(text: str, limit: int) -> str:
    """Windows の数え方 (絵文字は 2 文字) で limit 文字までにする。絵文字の途中では切らない。"""
    return text.encode("utf-16-le")[:limit * 2].decode("utf-16-le", errors="ignore")


def _length(text: str) -> int:
    return len(text.encode("utf-16-le", errors="surrogatepass")) // 2


def _fix(name: str, limit: int) -> str:
    name = CONTROL.sub("_", name).encode("utf-16-le", errors="ignore").decode("utf-16-le", errors="ignore")
    if RESERVED.match(name.lstrip(" ")):
        name = f"_{name.lstrip(' ')}"
    return _cut(name, limit).rstrip(" .")


def folder_name(name: str) -> str:
    """保存先のサブフォルダの名前。点と空白だけなら空文字になる。"""
    return _fix(name, MAX_FOLDER) if WINDOWS else name


def file_name(folder: object, name: str) -> str:
    """folder に置くファイルの、拡張子を除いた名前。長すぎれば縮める。"""
    if not WINDOWS:
        return name
    limit = min(MAX_COMPONENT, MAX_PATH - _length(str(folder)) - 1) - SUFFIX_ROOM
    if limit < MIN_NAME:
        msg = "ERROR: 保存先のフォルダの名前が長すぎます。"
        raise NameTooLongError(msg)
    return _fix(name, limit)


def identity(path: object) -> str:
    """同じファイルを指すかを比べるための文字列。Windows は大文字と小文字を区別しない。"""
    return str(path).casefold() if WINDOWS else str(path)
