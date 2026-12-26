"""Redis の代わりに、SQLite のファイル 1 つへ保存する (Windows 版)。

このリポジトリのコードが使う操作だけを、redis-py (decode_responses=True) と同じ名前・引数・戻り値で持つ。
意味が Redis とずれないことは、tests/test_store.py を両方に対して実行して確かめる。
違いは 1 つだけで、pipeline の途中の操作が失敗したら、それまでの操作も取り消す (Redis は取り消さない)。
使うのは 1 つのプロセスだけとし、通知 (publish) もプロセスの中だけに届く。
"""
from __future__ import annotations

import contextlib
import json
import queue
import sqlite3
import threading
import time
import weakref
from typing import TYPE_CHECKING, Any

from redis.exceptions import DataError, RedisError, ResponseError

if TYPE_CHECKING:
    from collections.abc import Iterator

PURGE_INTERVAL = 3600  # 期限の切れた記録を、ファイルから消す間隔 (秒)
_ALIVE = "(expires IS NULL OR expires > ?)"


def _text(value: object) -> str:
    """保存する文字列にする。受け付ける型は redis-py と同じ。"""
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        return value.decode()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return repr(value)
    msg = f"Invalid input of type: {type(value).__name__!r}"
    raise DataError(msg)


class LocalStore:
    def __init__(self, path: str) -> None:
        self._lock = threading.RLock()
        self._depth = 0
        self._next_purge = 0.0
        self._subscribers: weakref.WeakSet[LocalPubSub] = weakref.WeakSet()
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")  # 電源が切れても、済んだ書き込みを失わない
        # value は、文字列はそのまま、hash と list は JSON
        self._db.execute("CREATE TABLE IF NOT EXISTS entries ("
                         "key TEXT PRIMARY KEY, kind TEXT NOT NULL, value TEXT NOT NULL, expires REAL) WITHOUT ROWID")

    def close(self) -> None:
        for subscriber in list(self._subscribers):
            subscriber.close()
        with self._lock:
            self._db.close()

    # ---- 内部: 1 件の読み書き ----------------------------------------------

    @contextlib.contextmanager
    def _transaction(self) -> Iterator[None]:
        """1 度に 1 つだけ実行し、途中で失敗したらすべて取り消す。入れ子なら、外側とまとめる。"""
        with self._lock:
            if self._depth:
                yield
                return
            try:
                self._db.execute("BEGIN IMMEDIATE")
                self._depth = 1
                try:
                    yield
                    self._purge()
                    self._db.execute("COMMIT")
                except BaseException:
                    if self._db.in_transaction:
                        self._db.execute("ROLLBACK")
                    raise
                finally:
                    self._depth = 0
            except sqlite3.Error as e:
                msg = f"local store: {e}"
                raise RedisError(msg) from e  # 呼び出し側は redis の例外を受け止める

    def _purge(self) -> None:
        now = time.time()
        if now >= self._next_purge:
            self._db.execute("DELETE FROM entries WHERE expires <= ?", (now,))
            self._next_purge = now + PURGE_INTERVAL

    def _query(self, sql: str, args: tuple) -> list[tuple]:
        with self._lock:
            try:
                return self._db.execute(sql, args).fetchall()
            except sqlite3.Error as e:
                msg = f"local store: {e}"
                raise RedisError(msg) from e

    def _load(self, key: str, kind: str) -> tuple[Any, float | None]:
        """(値, 期限)。無ければ値は None。"""
        rows = self._query(f"SELECT kind, value, expires FROM entries WHERE key = ? AND {_ALIVE}",  # noqa: S608
                           (key, time.time()))
        if not rows:
            return None, None
        found, value, expires = rows[0]
        if found != kind:
            msg = "WRONGTYPE Operation against a key holding the wrong kind of value"
            raise ResponseError(msg)
        return (value if kind == "string" else json.loads(value)), expires

    def _save(self, key: str, kind: str, value: Any, expires: float | None) -> None:  # noqa: ANN401
        if kind != "string":
            if not value:  # Redis と同じく、空になったものは消える
                self._db.execute("DELETE FROM entries WHERE key = ?", (key,))
                return
            value = json.dumps(value, ensure_ascii=False)
        self._db.execute("REPLACE INTO entries VALUES (?, ?, ?, ?)", (key, kind, value, expires))

    # ---- 全般 ----------------------------------------------------------------

    def ping(self) -> bool:
        self._query("SELECT 1", ())
        return True

    def exists(self, *keys: str) -> int:
        now = time.time()
        return sum(len(self._query(f"SELECT 1 FROM entries WHERE key = ? AND {_ALIVE}", (k, now)))  # noqa: S608
                   for k in keys)

    def delete(self, *keys: str) -> int:
        with self._transaction():
            now = time.time()
            return sum(self._db.execute(f"DELETE FROM entries WHERE key = ? AND {_ALIVE}", (k, now)).rowcount  # noqa: S608
                       for k in keys)

    def expire(self, key: str, seconds: int) -> bool:
        with self._transaction():
            now = time.time()
            return self._db.execute(f"UPDATE entries SET expires = ? WHERE key = ? AND {_ALIVE}",  # noqa: S608
                                    (now + seconds, key, now)).rowcount > 0

    def renamenx(self, src: str, dst: str) -> bool:
        with self._transaction():
            if not self.exists(src):
                msg = "no such key"
                raise ResponseError(msg)
            if self.exists(dst):
                return False
            self._db.execute("DELETE FROM entries WHERE key = ?", (dst,))  # 期限切れで残っているもの
            self._db.execute("UPDATE entries SET key = ? WHERE key = ?", (dst, src))
            return True

    def scan_iter(self, match: str = "*", count: int | None = None) -> Iterator[str]:  # noqa: ARG002
        """呼んだ時点の一覧を返す。取り出しながら書き換えてもよい。"""
        return iter([k for k, in self._query(f"SELECT key FROM entries WHERE key GLOB ? AND {_ALIVE}",  # noqa: S608
                                             (match, time.time()))])

    # ---- 文字列 --------------------------------------------------------------

    def set(self, key: str, value: object, ex: int | None = None, nx: bool = False) -> bool | None:  # noqa: FBT001, FBT002
        text = _text(value)
        with self._transaction():
            if nx and self.exists(key):
                return None
            self._save(key, "string", text, None if ex is None else time.time() + ex)
            return True

    def get(self, key: str) -> str | None:
        return self._load(key, "string")[0]

    # ---- hash ----------------------------------------------------------------

    def hset(self, key: str, field: str | None = None, value: object = None,
             mapping: dict | None = None) -> int:
        """新しく作った項目の数を返す。"""
        items = {**({} if field is None else {field: value}), **(mapping or {})}
        if not items:
            msg = "'hset' with no key value pairs"
            raise DataError(msg)
        items = {_text(k): _text(v) for k, v in items.items()}
        with self._transaction():
            data, expires = self._load(key, "hash")
            data = data or {}
            created = len(items.keys() - data.keys())
            self._save(key, "hash", {**data, **items}, expires)
            return created

    def hget(self, key: str, field: str) -> str | None:
        return self.hgetall(key).get(field)

    def hmget(self, key: str, fields: tuple[str, ...]) -> list[str | None]:
        data = self.hgetall(key)
        return [data.get(f) for f in fields]

    def hgetall(self, key: str) -> dict[str, str]:
        return self._load(key, "hash")[0] or {}

    def hincrby(self, key: str, field: str, amount: int = 1) -> int:
        with self._transaction():
            try:
                total = int(self.hget(key, field) or 0) + amount
            except ValueError:
                msg = "hash value is not an integer"
                raise ResponseError(msg) from None
            self.hset(key, field, total)
            return total

    # ---- list ----------------------------------------------------------------

    def _change(self, key: str, change: Any) -> Any:  # noqa: ANN401
        """list を読み、change(list) で書き換えて保存する。change の戻り値を返す。"""
        with self._transaction():
            items, expires = self._load(key, "list")
            items = items or []
            result = change(items)
            self._save(key, "list", items, expires)
            return result

    def _push(self, key: str, values: tuple, *, front: bool) -> int:
        texts = [_text(v) for v in values]

        def change(items: list[str]) -> int:
            items[0 if front else len(items):0 if front else len(items)] = texts[::-1] if front else texts
            return len(items)
        return self._change(key, change)

    def rpush(self, key: str, *values: object) -> int:
        return self._push(key, values, front=False)

    def lpush(self, key: str, *values: object) -> int:
        return self._push(key, values, front=True)

    def lpop(self, key: str) -> str | None:
        return self._change(key, lambda items: items.pop(0) if items else None)

    def lmove(self, src: str, dst: str, wherefrom: str = "LEFT", whereto: str = "RIGHT") -> str | None:
        with self._transaction():
            value = self._change(
                src, lambda items: items.pop(0 if wherefrom == "LEFT" else -1) if items else None)
            if value is not None:
                self._push(dst, (value,), front=whereto == "LEFT")
            return value

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        items = self._load(key, "list")[0] or []
        stop = end + 1 if end >= 0 else len(items) + end + 1
        return items[start:max(stop, 0)]

    def lindex(self, key: str, index: int) -> str | None:
        items = self._load(key, "list")[0] or []
        return items[index] if -len(items) <= index < len(items) else None

    def llen(self, key: str) -> int:
        return len(self._load(key, "list")[0] or [])

    # ---- まとめて実行・通知 --------------------------------------------------

    def pipeline(self, transaction: bool = True) -> LocalPipeline:  # noqa: ARG002, FBT001, FBT002
        return LocalPipeline(self)

    def publish(self, channel: str, message: str) -> int:
        """届けた相手の数を返す。"""
        return sum(s.deliver(channel, _text(message)) for s in list(self._subscribers))

    def pubsub(self) -> LocalPubSub:
        subscriber = LocalPubSub()
        self._subscribers.add(subscriber)
        return subscriber


class LocalPipeline:
    """操作をためて、execute で 1 度に実行する。間に、ほかの操作は割り込まない。"""

    def __init__(self, store: LocalStore) -> None:
        self._store = store
        self._calls: list[tuple] = []

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        method = getattr(self._store, name)  # 無い操作は、ここで AttributeError になる
        return lambda *args, **kwargs: self._calls.append((method, args, kwargs))

    def reset(self) -> None:
        self._calls = []

    def execute(self) -> list:
        calls, self._calls = self._calls, []
        with self._store._transaction():  # noqa: SLF001
            return [method(*args, **kwargs) for method, args, kwargs in calls]


class LocalPubSub:
    """通知の受け取り口。"""

    def __init__(self) -> None:
        self._channels: set[str] = set()
        self._messages: queue.SimpleQueue[dict | None] = queue.SimpleQueue()

    def subscribe(self, channel: str) -> None:
        self._channels.add(channel)
        self._messages.put({"type": "subscribe", "pattern": None, "channel": channel, "data": len(self._channels)})

    def deliver(self, channel: str, message: str) -> bool:
        if channel not in self._channels:
            return False
        self._messages.put({"type": "message", "pattern": None, "channel": channel, "data": message})
        return True

    def listen(self) -> Iterator[dict]:
        """通知が来るまで待ち、1 つずつ返す。close() で終わる。"""
        while (message := self._messages.get()) is not None:
            yield message

    def close(self) -> None:
        self._messages.put(None)
