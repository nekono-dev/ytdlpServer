"""dispatcher.py / updater.py / backends.py の単体テスト。"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import FakeRedis, load_service

ROOT = Path(__file__).resolve().parent.parent
SRC = str(ROOT / "services" / "worker" / "src")
COMMON = str(ROOT / "services" / "common")


class UpdaterTest(unittest.TestCase):
    def setUp(self) -> None:
        for n in ("updater", "jobs", "dispatcher", "backends", "cookies"):
            sys.modules.pop(n, None)
        sys.path[:0] = [SRC, COMMON]
        import updater
        self.updater = updater
        self.redis = FakeRedis()
        self.tmp = tempfile.mkdtemp()

    def tearDown(self) -> None:
        sys.path.remove(SRC)
        sys.path.remove(COMMON)

    def test_asset_name_by_arch(self) -> None:
        with mock.patch.object(self.updater, "is_musl", return_value=True):
            with mock.patch("platform.machine", return_value="x86_64"):
                self.assertEqual(self.updater.asset_name(), "yt-dlp_musllinux")
            with mock.patch("platform.machine", return_value="aarch64"):
                self.assertEqual(self.updater.asset_name(), "yt-dlp_musllinux_aarch64")
        with mock.patch("platform.machine", return_value="mips"), \
                self.assertRaises(RuntimeError):
            self.updater.asset_name()

    def test_verify_checksum(self) -> None:
        p = Path(self.tmp) / "yt-dlp_musllinux"
        p.write_bytes(b"hello")
        digest = self.updater._sha256_of(p)
        sums = f"{digest}  yt-dlp_musllinux\nabc  other\n"
        self.assertTrue(
            self.updater._verify_checksum(p, sums, "yt-dlp_musllinux"))
        self.assertFalse(
            self.updater._verify_checksum(p, "deadbeef  yt-dlp_musllinux\n",
                                           "yt-dlp_musllinux"))

    def test_check_and_update_skips_within_interval(self) -> None:
        cfg = self.updater.UpdaterConfig(
            ytdlp_dir=Path(self.tmp), update_interval=21600)
        self.redis.hset(self.updater.UPDATER_HASH_KEY, mapping={
            "checked_at": str(time.time())})
        with mock.patch.object(self.updater, "latest_tag") as latest:
            self.updater.check_and_update(self.redis, cfg)
        latest.assert_not_called()

    def test_check_and_update_checks_when_due(self) -> None:
        cfg = self.updater.UpdaterConfig(
            ytdlp_dir=Path(self.tmp), update_interval=100)
        self.redis.hset(self.updater.UPDATER_HASH_KEY, mapping={
            "checked_at": str(time.time() - 1000)})
        with mock.patch.object(self.updater, "latest_tag", return_value="2099.01.01") as latest, \
                mock.patch.object(self.updater, "fetch_and_apply") as fetch, \
                mock.patch.object(self.updater, "_installed_version", return_value=None):
            self.updater.check_and_update(self.redis, cfg)
        latest.assert_called_once()
        fetch.assert_called_once_with(cfg, "2099.01.01")
        self.assertEqual(
            self.redis.hgetall(self.updater.UPDATER_HASH_KEY)["current"], "2099.01.01")

    def test_check_and_update_no_op_when_already_current(self) -> None:
        cfg = self.updater.UpdaterConfig(ytdlp_dir=Path(self.tmp))
        current_dir = Path(self.tmp) / "versions" / "2099.01.01"
        current_dir.mkdir(parents=True)
        (Path(self.tmp) / "current").symlink_to(Path("versions") / "2099.01.01")
        with mock.patch.object(self.updater, "latest_tag", return_value="2099.01.01"), \
                mock.patch.object(self.updater, "fetch_and_apply") as fetch, \
                mock.patch.object(
                    self.updater, "_installed_version", return_value="2099.01.01"):
            self.updater.check_and_update(self.redis, cfg)
        fetch.assert_not_called()

    def test_check_and_update_records_error_on_failure(self) -> None:
        cfg = self.updater.UpdaterConfig(ytdlp_dir=Path(self.tmp))
        with mock.patch.object(
                self.updater, "latest_tag", side_effect=OSError("network down")):
            self.updater.check_and_update(self.redis, cfg)
        h = self.redis.hgetall(self.updater.UPDATER_HASH_KEY)
        self.assertIn("network down", h["last_error"])

    def test_force_respects_cooldown(self) -> None:
        cfg = self.updater.UpdaterConfig(
            ytdlp_dir=Path(self.tmp), update_cooldown=1800)
        self.redis.hset(self.updater.UPDATER_HASH_KEY, mapping={
            "checked_at": str(time.time())})
        with mock.patch.object(self.updater, "latest_tag") as latest:
            self.updater.check_and_update(self.redis, cfg, force=True)
        latest.assert_not_called()


class BackendsTest(unittest.TestCase):
    def setUp(self) -> None:
        for n in ("backends", "jobs", "updater", "dispatcher", "cookies"):
            sys.modules.pop(n, None)
        sys.path[:0] = [SRC, COMMON]
        import backends
        self.backends = backends

    def tearDown(self) -> None:
        sys.path.remove(SRC)
        sys.path.remove(COMMON)


class DispatcherTest(unittest.TestCase):
    def setUp(self) -> None:
        for n in ("dispatcher", "jobs", "updater", "backends", "cookies"):
            sys.modules.pop(n, None)
        sys.path[:0] = [SRC, COMMON]
        import dispatcher
        self.dispatcher = dispatcher
        self.redis = FakeRedis()

    def tearDown(self) -> None:
        sys.path.remove(SRC)
        sys.path.remove(COMMON)

    def make(self) -> object:
        cfg = self.dispatcher.Config()
        backend = mock.Mock()
        backend.wake_event = mock.Mock()
        backend.wake_event.is_set.return_value = False
        updater_cfg = mock.Mock()
        d = self.dispatcher.Dispatcher(cfg, backend, self.redis, updater_cfg)
        return d

    def test_backoff_increases_then_resets(self) -> None:
        d = self.make()
        self.assertEqual(d._backoff_seconds(), 0)
        d._consecutive_failures = 1
        self.assertEqual(d._backoff_seconds(), 5)
        d._consecutive_failures = 3
        self.assertEqual(d._backoff_seconds(), 20)
        d._consecutive_failures = 10
        self.assertEqual(d._backoff_seconds(), 60)  # 上限で頭打ち

    def test_consume_exits_updates_failure_streak(self) -> None:
        d = self.make()
        d.backend.pop_recent_exits.return_value = [("a", 1), ("b", 1)]
        d._consume_exits()
        self.assertEqual(d._consecutive_failures, 2)
        d.backend.pop_recent_exits.return_value = [("c", 0)]
        d._consume_exits()
        self.assertEqual(d._consecutive_failures, 0)

    def test_start_one_starts_backend_worker(self) -> None:
        d = self.make()
        d._start_one()
        d.backend.start_worker.assert_called_once()


if __name__ == "__main__":
    unittest.main()
