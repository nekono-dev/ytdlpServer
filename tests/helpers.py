"""テスト用ヘルパ。同名のモジュール(main など)が衝突するため、
サービスごとに sys.modules を入れ替えて読み込む。"""
from __future__ import annotations

import importlib
import os
import sys
import tempfile
from pathlib import Path

import redis as redis_module

ROOT = Path(__file__).resolve().parent.parent
_NAMES = (
    "main", "api_app", "probe", "worker_run", "download", "login_app", "cookies", "session", "browser", "netscape",
    "jobs", "updater", "dispatcher", "dispatch", "backends", "ytdlp_options", "ytdlp_process",
    "intakes", "job_status", "site_settings", "thumbnails")


class FakePipeline:
    """操作をためて、execute で順に実行する。"""

    def __init__(self, client: FakeRedis) -> None:
        self.client = client
        self.calls: list[tuple] = []

    def __getattr__(self, name: str) -> object:
        getattr(self.client, name)  # 無い操作は、ここで分かるようにする
        return lambda *a, **kw: self.calls.append((name, a, kw))

    def reset(self) -> None:
        self.calls = []

    def execute(self) -> list:
        calls, self.calls = self.calls, []
        return [getattr(self.client, name)(*a, **kw) for name, a, kw in calls]


class FakeRedis:
    """テストに必要な最小限の Redis 互換(hash / list / string / scan)。"""

    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, str]] = {}
        self.lists: dict[str, list[str]] = {}
        self.strings: dict[str, str] = {}
        self.published: list[tuple[str, str]] = []

    def ping(self) -> bool:
        return True

    # ---- hash ----------------------------------------------------------

    def hset(self, key: str, field: str | None = None, value: str | None = None,
              mapping: dict | None = None) -> int:
        h = self.hashes.setdefault(key, {})
        if mapping is not None:
            created = sum(1 for k in mapping if k not in h)
            h.update({k: str(v) for k, v in mapping.items()})
            return created
        created = 0 if field in h else 1
        h[str(field)] = str(value)
        return created

    def hget(self, key: str, field: str) -> str | None:
        return self.hashes.get(key, {}).get(field)

    def hmget(self, key: str, fields: tuple[str, ...]) -> list[str | None]:
        return [self.hashes.get(key, {}).get(f) for f in fields]

    def pipeline(self, transaction: bool = True) -> FakePipeline:  # noqa: ARG002, FBT001, FBT002
        return FakePipeline(self)

    def hgetall(self, key: str) -> dict[str, str]:
        return dict(self.hashes.get(key, {}))

    def hincrby(self, key: str, field: str, n: int = 1) -> int:
        h = self.hashes.setdefault(key, {})
        h[field] = str(int(h.get(field, "0")) + n)
        return int(h[field])

    # ---- string (リース) -------------------------------------------------

    def set(self, key: str, value: str, ex: int | None = None,  # noqa: ARG002
            nx: bool = False) -> bool | None:
        if nx and key in self.strings:
            return None
        self.strings[key] = str(value)
        return True

    def get(self, key: str) -> str | None:
        return self.strings.get(key)

    # ---- 汎用 ------------------------------------------------------------

    def expire(self, *_a: object) -> bool:
        return True

    def exists(self, *keys: str) -> int:
        return sum(k in self.hashes or k in self.lists or k in self.strings for k in keys)

    def delete(self, *keys: str) -> int:
        n = 0
        for key in keys:
            n += int(self.hashes.pop(key, None) is not None)
            n += int(self.lists.pop(key, None) is not None)
            n += int(self.strings.pop(key, None) is not None)
        return n

    def scan_iter(self, match: str = "*", count: int = 10) -> list[str]:  # noqa: ARG002
        prefix = match.rstrip("*")
        keys = set(self.hashes) | set(self.lists) | set(self.strings)
        return [k for k in keys if k.startswith(prefix)]

    def rename(self, src: str, dst: str) -> bool:
        if src not in self.hashes:
            msg = "no such key"
            raise redis_module.exceptions.ResponseError(msg)
        self.hashes[dst] = self.hashes.pop(src)
        return True

    def renamenx(self, src: str, dst: str) -> bool:
        if src not in self.hashes:
            msg = "no such key"
            raise redis_module.exceptions.ResponseError(msg)
        if dst in self.hashes:
            return False
        self.hashes[dst] = self.hashes.pop(src)
        return True

    # ---- list ------------------------------------------------------------

    def rpush(self, key: str, *vals: str) -> int:
        self.lists.setdefault(key, []).extend(vals)
        return len(self.lists[key])

    def lpush(self, key: str, *vals: str) -> int:
        self.lists.setdefault(key, [])[0:0] = list(vals)
        return len(self.lists[key])

    def lpop(self, key: str) -> str | None:
        lst = self.lists.get(key)
        if not lst:
            return None
        v = lst.pop(0)
        if not lst:
            self.lists.pop(key, None)
        return v

    def lindex(self, key: str, index: int) -> str | None:
        lst = self.lists.get(key, [])
        return lst[index] if index < len(lst) else None

    def llen(self, key: str) -> int:
        return len(self.lists.get(key, []))

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        lst = self.lists.get(key, [])
        if end == -1:
            return list(lst[start:])
        return list(lst[start:end + 1])

    def lmove(
            self, src: str, dst: str, wherefrom: str, whereto: str) -> str | None:
        lst = self.lists.get(src)
        if not lst:
            return None
        v = lst.pop(0 if wherefrom.upper() == "LEFT" else -1)
        if not lst:
            self.lists.pop(src, None)
        dst_list = self.lists.setdefault(dst, [])
        if whereto.upper() == "LEFT":
            dst_list.insert(0, v)
        else:
            dst_list.append(v)
        return v

    # ---- pub/sub (通知の記録のみ。購読は行わない) -------------------------

    def publish(self, channel: str, message: str) -> int:
        self.published.append((channel, message))
        return 0


_BODIES = {"api": "api_app", "worker": "worker_run", "browser": "login_app"}


def load_service(service_dir: str, cookie_dir: str | None = None,
                 fake_redis: FakeRedis | None = None, *, entry: bool = False) -> object:
    """services/ 配下の api / worker / browser の本体を新規に読み込んで返す。

    entry なら、起動だけを受け持つ main モジュールを返す。
    """
    os.environ["COOKIE_DIR"] = cookie_dir or tempfile.mkdtemp(prefix="cookies-test-")
    os.environ["SETTINGS_DIR"] = tempfile.mkdtemp(prefix="settings-test-")
    os.environ["THUMBNAIL_DIR"] = tempfile.mkdtemp(prefix="thumbnails-test-")
    for n in _NAMES:
        sys.modules.pop(n, None)
    src = str(ROOT / "services" / service_dir / "src")
    common = str(ROOT / "services" / "common")  # 実行時はイメージ内で src と同じ場所に置かれる
    sys.path[:0] = [src, common]
    try:
        body = importlib.import_module(_BODIES[service_dir])
        if service_dir == "browser":
            importlib.import_module("browser")   # 本体は読み込まない。テストが sys.modules から使う
        if hasattr(body, "redis_client"):
            body.redis_client = fake_redis or FakeRedis()
        return importlib.import_module("main") if entry else body
    finally:
        sys.path.remove(src)
        sys.path.remove(common)
