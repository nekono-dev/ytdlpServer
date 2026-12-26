"""キューと記録の保存先。Docker 版は Redis、Windows 版は SQLite のファイル (local_store.py) を使う。"""
from __future__ import annotations

from typing import TYPE_CHECKING

import redis

if TYPE_CHECKING:
    from local_store import LocalStore


def connect(url: str) -> redis.Redis | LocalStore:
    """`sqlite:<ファイルのパス>` なら LocalStore、それ以外は Redis。つながるかは ping() で確かめる。"""
    if url.startswith("sqlite:"):
        from local_store import LocalStore  # noqa: PLC0415 (Docker 版では読み込まない)
        return LocalStore(url.removeprefix("sqlite:"))
    return redis.Redis.from_url(url, decode_responses=True)
