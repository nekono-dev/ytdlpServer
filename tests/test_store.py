"""保存先 (common/store.py) の単体テスト。

同じテストを、LocalStore と本物の Redis の両方に対して実行し、意味がずれていないことを確かめる。
Redis の分は、REDIS_TEST_URL があるときだけ動く。中身を消すため、空の Redis だけを使う。
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import redis

COMMON = str(Path(__file__).resolve().parent.parent / "services" / "common")
sys.path.insert(0, COMMON)
from local_store import LocalStore  # noqa: E402
from store import connect  # noqa: E402

sys.path.remove(COMMON)


class Contract:
    """どちらの保存先でも成り立つこと。"""

    elapse = staticmethod(time.sleep)  # 時間を進める

    def test_hash(self) -> None:
        self.assertEqual(self.r.hset("h", mapping={"a": "1", "b": 2, "c": 0.5}), 3)
        self.assertEqual(self.r.hset("h", mapping={"a": "9", "d": "題名"}), 1, "新しく作った項目の数を返す")
        self.assertEqual(self.r.hset("h", "a", "8"), 0)
        self.assertEqual(self.r.hgetall("h"), {"a": "8", "b": "2", "c": "0.5", "d": "題名"})
        self.assertEqual((self.r.hget("h", "d"), self.r.hget("h", "x"), self.r.hget("none", "x")), ("題名", None, None))
        self.assertEqual(self.r.hmget("h", ("d", "x", "a")), ["題名", None, "8"])
        self.assertEqual(self.r.hmget("none", ("d", "x")), [None, None])
        self.assertEqual(self.r.hgetall("none"), {})
        self.assertEqual((self.r.hincrby("h", "b", 3), self.r.hincrby("n", "x", 1)), (5, 1))
        self.assertEqual(self.r.hget("h", "b"), "5")
        with self.assertRaises(redis.ResponseError):
            self.r.hincrby("h", "d", 1)

    def test_list(self) -> None:
        self.assertEqual(self.r.rpush("l", "a", "b", "c"), 3)
        self.assertEqual(self.r.lpush("l", "y", "z"), 5)
        self.assertEqual(self.r.lrange("l", 0, -1), ["z", "y", "a", "b", "c"])
        for (start, end), expected in {
                (1, 2): ["y", "a"], (0, 0): ["z"], (-2, -1): ["b", "c"], (3, 99): ["b", "c"],
                (1, -2): ["y", "a", "b"], (4, 1): [], (0, -9): []}.items():
            with self.subTest(start=start, end=end):
                self.assertEqual(self.r.lrange("l", start, end), expected)
        self.assertEqual([self.r.lindex("l", i) for i in (0, 4, 5, -1, -6)], ["z", "c", None, "c", None])
        self.assertEqual((self.r.llen("l"), self.r.lpop("l"), self.r.llen("l")), (5, "z", 4))
        self.assertEqual((self.r.llen("none"), self.r.lpop("none"), self.r.lindex("none", 0),
                          self.r.lrange("none", 0, -1)), (0, None, None, []))

    def test_lmove(self) -> None:
        self.r.rpush("src", "a", "b", "c")
        self.r.rpush("dst", "x")
        self.assertEqual(self.r.lmove("src", "dst", "LEFT", "RIGHT"), "a")
        self.assertEqual(self.r.lmove("src", "dst", "RIGHT", "LEFT"), "c")
        self.assertEqual((self.r.lrange("src", 0, -1), self.r.lrange("dst", 0, -1)), (["b"], ["c", "x", "a"]))
        self.r.lmove("src", "dst", "LEFT", "RIGHT")
        self.assertEqual(self.r.exists("src"), 0, "空になったものは消える")
        self.assertIsNone(self.r.lmove("src", "dst", "LEFT", "RIGHT"))
        self.assertEqual(self.r.llen("dst"), 4)

    def test_keys(self) -> None:
        self.r.set("p:1", "a")
        self.r.hset("p:[2]", "f", "v")
        self.r.rpush("P:3", "x")
        self.r.rpush("px", "x")
        self.assertEqual(sorted(self.r.scan_iter(match="p:*", count=200)), ["p:1", "p:[2]"])
        self.assertEqual(self.r.exists("p:1", "P:3", "none", "p:1"), 3)
        self.assertEqual(self.r.delete("p:1", "none", "P:3"), 2)
        self.assertEqual(self.r.delete("p:1"), 0)
        for key in self.r.scan_iter(match="p*"):   # 一覧を取り出しながら消せる
            self.r.delete(key)
        self.assertEqual(list(self.r.scan_iter(match="p*")), [])

    def test_string(self) -> None:
        self.assertIs(self.r.set("s", "1"), True)
        self.assertIsNone(self.r.set("s", "2", nx=True))
        self.assertEqual(self.r.get("s"), "1")
        self.assertTrue(self.r.set("s", "3"))
        self.assertTrue(self.r.set("t", "4", nx=True, ex=100))
        self.assertEqual((self.r.get("s"), self.r.get("t"), self.r.get("none")), ("3", "4", None))

    def test_renamenx(self) -> None:
        self.r.hset("a", mapping={"x": "1"})
        self.r.hset("b", mapping={"x": "2"})
        self.assertFalse(self.r.renamenx("a", "b"))
        self.assertEqual((self.r.hget("a", "x"), self.r.hget("b", "x")), ("1", "2"))
        self.assertTrue(self.r.renamenx("a", "c"))
        self.assertEqual((self.r.exists("a"), self.r.hget("c", "x")), (0, "1"))
        with self.assertRaises(redis.exceptions.ResponseError):
            self.r.renamenx("a", "d")

    def test_wrong_kind(self) -> None:
        self.r.set("s", "1")
        for call in (lambda: self.r.hset("s", "f", "v"), lambda: self.r.rpush("s", "v"), lambda: self.r.hgetall("s")):
            with self.assertRaises(redis.ResponseError):
                call()
        self.assertEqual(self.r.get("s"), "1")

    def test_expiry(self) -> None:
        r = self.r
        r.set("lease", "1", ex=1)
        r.set("renewed", "1", ex=1)
        r.set("renewed", "1", ex=100)
        r.set("cleared", "1", ex=1)
        r.set("cleared", "1")                       # ex の無い set は、期限を無くす
        for key in ("hash", "moved"):
            r.hset(key, "f", "v")
            self.assertTrue(r.expire(key, 1))
        r.hset("hash", "g", "v")                    # 項目を足しても、期限はそのまま
        r.renamenx("moved", "moved2")               # 名前を変えても、期限はそのまま
        r.hset("dst", "old", "1")
        r.expire("dst", 1)
        r.rpush("list", "a")
        r.expire("list", 1)
        r.rpush("list", "b")
        self.assertFalse(r.expire("none", 100))
        self.assertEqual(r.exists("lease", "hash", "moved2", "dst", "list"), 5)
        self.elapse(1.2)
        self.assertEqual(r.exists("lease", "hash", "moved2", "dst", "list"), 0)
        self.assertEqual((r.get("lease"), r.hgetall("hash"), r.lrange("list", 0, -1)), (None, {}, []))
        self.assertEqual(sorted(r.scan_iter()), ["cleared", "renewed"])
        self.assertEqual((r.delete("lease"), r.expire("hash", 100)), (0, False))
        self.assertTrue(r.set("lease", "2", nx=True))
        self.assertEqual(r.hset("hash", "g", "v"), 1, "期限の切れた項目は残っていない")
        r.hset("src", "new", "1")
        self.assertTrue(r.renamenx("src", "dst"))
        self.assertEqual(r.hgetall("dst"), {"new": "1"})
        self.assertEqual(r.rpush("list", "c"), 1)

    def test_pipeline(self) -> None:
        self.r.rpush("requests", "a", "b")
        pipe = self.r.pipeline(transaction=True)
        pipe.lpop("requests")
        pipe.hset("intake", mapping={"x": "1"})
        pipe.expire("intake", 100)
        pipe.get("none")
        self.assertEqual(self.r.llen("requests"), 2, "execute までは実行しない")
        self.assertEqual(pipe.execute(), ["a", 1, True, None])
        self.assertEqual(pipe.execute(), [], "2 度は実行しない")
        pipe.lpop("requests")
        pipe.reset()
        pipe.hmget("intake", ("x", "y"))
        self.assertEqual(pipe.execute(), [["1", None]])
        self.assertEqual(self.r.lrange("requests", 0, -1), ["b"])

    def test_pipeline_failure_changes_nothing(self) -> None:
        self.r.hset("intake", "x", "1")
        pipe = self.r.pipeline(transaction=True)
        pipe.delete("intake")
        pipe.rpush("queue", {"保存できない": "型"})
        with self.assertRaises(redis.DataError):
            pipe.execute()
        self.assertEqual((self.r.exists("intake"), self.r.exists("queue")), (1, 0))

    def test_invalid_values_are_rejected(self) -> None:
        for value in (None, True, ["a"], {"a": 1}):
            with self.subTest(value=value), self.assertRaises(redis.DataError):
                self.r.hset("h", mapping={"f": value})
        with self.assertRaises(redis.DataError):
            self.r.hset("h", mapping={})
        self.assertEqual(self.r.exists("h"), 0)

    def test_concurrent_use(self) -> None:
        """同時に取り出しても、同じものを 2 度取らず、数え落としもない。"""
        self.r.rpush("q", *map(str, range(200)))
        self.r.hset("race", "x", "1")
        errors: list[BaseException] = []
        won: list[bool] = []

        def work(n: int) -> None:
            try:
                while self.r.lmove("q", f"done:{n}", "LEFT", "RIGHT"):
                    self.r.hincrby("count", "n", 1)
                try:
                    won.append(self.r.renamenx("race", f"won:{n}"))
                except redis.ResponseError:
                    pass
            except BaseException as e:  # noqa: BLE001
                errors.append(e)
        threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        done = [v for k in self.r.scan_iter(match="done:*") for v in self.r.lrange(k, 0, -1)]
        self.assertEqual(sorted(map(int, done)), list(range(200)))
        self.assertEqual((self.r.hget("count", "n"), won), ("200", [True]))

    def test_notification(self) -> None:
        self.assertEqual(self.r.publish("c", "nobody"), 0)
        sub = self.r.pubsub()
        self.addCleanup(sub.close)
        sub.subscribe("c")
        messages = sub.listen()
        self.assertEqual(next(messages)["type"], "subscribe")
        self.assertEqual((self.r.publish("other", "x"), self.r.publish("c", "queued")), (0, 1))
        message = next(messages)
        self.assertEqual((message["type"], message["channel"], message["data"]), ("message", "c", "queued"))


class LocalStoreTest(Contract, unittest.TestCase):
    def setUp(self) -> None:
        self.path = str(Path(tempfile.mkdtemp()) / "日本語" / "data.db")
        Path(self.path).parent.mkdir()
        self.r = connect(f"sqlite:{self.path}")
        self.assertIsInstance(self.r, LocalStore)
        self.addCleanup(lambda: self.r.close())

    def test_expiry(self) -> None:
        # 書き込みの遅いディスクでは、確かめる前に 1 秒の期限が過ぎる。時計を止め、待つ代わりに進める
        now = time.time()

        def elapse(seconds: float) -> None:
            nonlocal now
            now += seconds
        with mock.patch("time.time", side_effect=lambda: now), mock.patch.object(self, "elapse", elapse):
            super().test_expiry()

    def test_kept_after_reopen(self) -> None:
        self.r.rpush("queue", "題名")
        self.r.hset("job", mapping={"a": "1"})
        self.r.expire("job", 100)
        self.r.close()
        with self.assertRaises(redis.RedisError):
            self.r.ping()
        self.r = connect(f"sqlite:{self.path}")
        self.assertTrue(self.r.ping())
        self.assertEqual((self.r.lpop("queue"), self.r.hgetall("job")), ("題名", {"a": "1"}))

    def test_expired_records_are_removed_from_file(self) -> None:
        self.r.set("old", "1", ex=10)
        self.r.set("keep", "1")
        with mock.patch("time.time", return_value=time.time() + 7200):
            self.r.set("other", "1")
        self.assertEqual(self.r._db.execute("SELECT key FROM entries ORDER BY key").fetchall(), [("keep",), ("other",)])

    def test_failed_command_in_pipeline_is_undone(self) -> None:
        self.r.set("s", "1")
        self.r.rpush("requests", "a")
        pipe = self.r.pipeline()
        pipe.lpop("requests")
        pipe.hset("s", "f", "v")
        with self.assertRaises(redis.ResponseError):
            pipe.execute()
        self.assertEqual(self.r.lrange("requests", 0, -1), ["a"])
        self.r.rpush("requests", "b")   # 失敗の後も使える
        self.assertEqual(self.r.llen("requests"), 2)

    def test_killed_process_loses_nothing(self) -> None:
        """書き込みの途中で強制的に止めても、まとめた操作が半分だけ残らない。"""
        script = f"""if 1:
            import sys; sys.path.insert(0, {COMMON!r})
            from local_store import LocalStore
            r = LocalStore({self.path!r}); i = 0
            while True:
                r.hset(f"intake:{{i}}", "x", "1")
                pipe = r.pipeline(); pipe.delete(f"intake:{{i}}"); pipe.rpush("queue", str(i)); pipe.execute()
                print(i, flush=True); i += 1"""
        self.r.close()
        child = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True)
        for _ in range(30):
            child.stdout.readline()
        child.kill()
        done = 30 + len(child.stdout.read().split())
        child.wait()
        child.stdout.close()
        self.r = connect(f"sqlite:{self.path}")
        queued = [int(x) for x in self.r.lrange("queue", 0, -1)]
        self.assertEqual(queued, list(range(len(queued))))
        self.assertIn(len(queued) - done, (0, 1))
        self.assertLessEqual({int(k.partition(":")[2]) for k in self.r.scan_iter(match="intake:*")}, {len(queued)})


@unittest.skipUnless(os.environ.get("REDIS_TEST_URL"), "REDIS_TEST_URL が無い")
class RedisTest(Contract, unittest.TestCase):
    def setUp(self) -> None:
        self.r = connect(os.environ["REDIS_TEST_URL"])
        self.assertIsInstance(self.r, redis.Redis)
        if self.r.dbsize():
            self.fail("REDIS_TEST_URL の Redis が空でない。使っているものを消さないよう、中止する")
        self.addCleanup(self.r.flushdb)


if __name__ == "__main__":
    unittest.main()
