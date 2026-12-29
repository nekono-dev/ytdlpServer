"""セッション更新の事前通知: 期限の読み取り、適応型の推定、1 度だけの通知、設定。"""
from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from helpers import FakeRedis, load_service

DAY = 24 * 60 * 60


def cookie_line(expires: int) -> bytes:
    return f".example.com\tTRUE\t/\tTRUE\t{expires}\tname\tvalue\n".encode()


class ReloginTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.mkdtemp()
        self.redis = FakeRedis()
        self.api = load_service("api", self.dir, self.redis)
        self.cookies = self.api.cookies
        self.relogin = sys.modules["relogin"]
        self.events = sys.modules["push_events"]
        # 利用者が追加したサイトとして登録する (プリセット名に依存しない)
        self.cookies.add_history("example", "https://example.com/", ["example.com"])

    def put(self, expires: int = 0) -> None:
        body = b"# Netscape HTTP Cookie File\n" + cookie_line(0)
        if expires:
            body += cookie_line(expires)
        self.cookies.save_profile("example", body)

    def queued(self) -> list[dict]:
        return [json.loads(e) for e in self.redis.lrange(self.events.KEY, 0, -1)]

    def test_latest_cookie_expiry_is_session_expiry(self) -> None:
        now = int(time.time())
        self.put(now + 10 * DAY)
        Path(self.dir, "example.txt").write_bytes(
            b"# Netscape\n" + cookie_line(now + DAY) + cookie_line(now + 10 * DAY) + cookie_line(0))
        self.assertEqual(self.cookies.cookie_expires_at("example"), now + 10 * DAY)
        self.cookies.record_login("example", now - DAY)
        self.assertEqual(self.cookies.session_expires_at("example"), now + 10 * DAY)

    def test_first_time_without_expiry_uses_30_days(self) -> None:
        now = time.time()
        self.put()
        self.cookies.record_login("example", now)
        self.assertEqual(self.cookies.session_expires_at("example"), now + 30 * DAY)

    def test_adaptive_lifespan_is_learned_on_failure(self) -> None:
        now = time.time()
        self.put(int(now + 365 * DAY))   # cookie の期限は遠い
        self.cookies.record_login("example", now - 40 * DAY)
        self.cookies.mark_expired(self.redis, "example")
        record = self.cookies.login_record("example")
        self.assertAlmostEqual(record["lifespan"], 40 * DAY, delta=60)
        # 次のログインでは、前回もった日数のほうが早いのでそちらで推定する
        self.cookies.record_login("example", now)
        self.assertAlmostEqual(self.cookies.session_expires_at("example"), now + 40 * DAY, delta=60)
        # 同じログインで 2 度は学習し直さない
        self.cookies.mark_expired(self.redis, "example")
        self.assertAlmostEqual(self.cookies.login_record("example")["lifespan"], 40 * DAY, delta=60)

    def test_notify_once_at_days_before_and_time(self) -> None:
        # 期限は 10 日後の正午。3 日前の 09:00 に知らせる設定 (既定)
        expires = datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(days=10)
        self.put(int(expires.timestamp()))
        self.cookies.record_login("example", time.time() - DAY)
        at = self.relogin.notify_at(expires.timestamp(), self.relogin.DEFAULT)
        self.assertEqual(datetime.fromtimestamp(at).astimezone().strftime("%H:%M"), "09:00")
        self.assertEqual((expires.date() - datetime.fromtimestamp(at).astimezone().date()).days, 3)
        self.assertEqual(self.relogin.check(self.redis, at - 60), [])
        self.assertEqual(self.relogin.check(self.redis, at), ["example"])
        events = self.queued()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["kind"], "relogin")
        self.assertEqual(events[0]["profile"], "example")
        self.assertIn("前回のログインから時間が経っています", events[0]["texts"]["ja"])
        self.assertIn("セッションを更新してください", events[0]["texts"]["ja"])
        # 繰り返さない。表示だけが残る
        self.assertEqual(self.relogin.check(self.redis, at + 7 * DAY), [])
        self.assertTrue(self.cookies.relogin_required("example"))
        # ログインし直すと表示が消え、次回分が数え直される
        self.cookies.record_login("example", at + 7 * DAY)
        self.assertFalse(self.cookies.relogin_required("example"))

    def test_disabled_site_and_expired_site_are_not_notified(self) -> None:
        now = time.time()
        self.put(int(now + DAY))
        self.cookies.record_login("example", now - 40 * DAY)
        self.relogin.save_setting("example", {"enabled": False, "days_before": 3, "time": "09:00"})
        self.assertEqual(self.relogin.check(self.redis, now), [])
        self.relogin.save_setting("example", {"enabled": True, "days_before": 7, "time": "20:00"})
        self.cookies.mark_expired(self.redis, "example")
        self.assertEqual(self.relogin.check(self.redis, now), [])

    def test_setting_validation_and_defaults(self) -> None:
        self.assertEqual(self.relogin.setting_of("example"),
                         {"enabled": True, "days_before": 3, "time": "09:00"})
        for bad in ({"days_before": 0}, {"days_before": 8}, {"days_before": "3"},
                    {"time": "9:00"}, {"time": "24:00"}, {"enabled": "yes"}, None):
            with self.assertRaises(ValueError, msg=bad):
                self.relogin.parse_setting(bad)
        saved = self.relogin.save_setting("example", {"enabled": True, "days_before": 7, "time": "20:00"})
        self.assertEqual(self.relogin.setting_of("example"), saved)

    def test_login_failure_notice_has_site_name_and_is_once(self) -> None:
        self.put()
        self.cookies.record_login("example", time.time() - DAY)
        self.events.add_login(self.redis, "題名", "https://example.com/v", "example")
        self.events.add_login(self.redis, "別の題名", "https://example.com/w", "example")
        events = self.queued()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["kind"], "login")
        self.assertEqual(events[0]["profile"], "example")
        self.assertTrue(events[0]["text"].startswith("example: "))
        history = self.events.history(self.redis)
        self.assertEqual(history[0]["profile"], "example")
        # ログインし直したら、次回の失敗ではまた知らせる
        self.cookies.record_login("example")
        self.events.add_login(self.redis, "題名", "https://example.com/v", "example")
        self.assertEqual(len(self.queued()), 2)

    def test_settings_api_lists_added_site(self) -> None:
        client = self.api.app.test_client()
        sites = client.get("/push/relogin-settings").get_json()["sites"]
        example = next(s for s in sites if s["name"] == "example")
        self.assertEqual(example["days_before"], 3)
        response = client.put("/push/relogin-settings/example",
                              json={"enabled": True, "days_before": 1, "time": "07:30"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.relogin.setting_of("example")["time"], "07:30")
        self.assertEqual(client.put("/push/relogin-settings/example",
                                    json={"days_before": 9}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
