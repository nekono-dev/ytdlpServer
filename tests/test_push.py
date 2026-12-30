"""通知: 暗号化、配信先への送信、端末の登録、どの出来事を知らせるか。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from helpers import FakeRedis, load_service

# RFC 8291 の付録 A の値
PLAIN = b"When I grow up, I want to be a watermelon"
SENDER_PRIVATE = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
RECEIVER_PRIVATE = "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94"
RECEIVER_PUBLIC = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
SALT = "DGv6ra1nlYgDCS1FRnbzlw"
BODY = ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3"
        "jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")
APPLE = "https://web.push.apple.com/abc"


class PushService(BaseHTTPRequestHandler):
    """偽の配信先。パスの数字の状態コードを返し、受け取ったものを残す。"""

    received: list[tuple[str, dict, bytes]] = []

    def do_POST(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.received.append((self.path, dict(self.headers), body))
        self.send_response(int(self.path.split("/")[1]))
        self.send_header("Location", "/201/redirected")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_: object) -> None:
        pass


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.redis = FakeRedis()
        self.dir = tempfile.mkdtemp()
        self.api = load_service("api", self.dir, self.redis)
        self.push = sys.modules["push"]
        self.events = sys.modules["push_events"]

    def receiver(self) -> tuple[ec.EllipticCurvePrivateKey, str, str]:
        key = ec.generate_private_key(ec.SECP256R1())
        return key, self.push.encode(self.push.public_bytes(key)), self.push.encode(os.urandom(16))

    def queued(self) -> list[tuple[str, str]]:
        return [(e["kind"], e["text"]) for e in map(json.loads, self.redis.lrange(self.events.KEY, 0, -1))]


class CryptoTest(Base):
    def test_matches_rfc8291_example(self) -> None:
        sender = ec.derive_private_key(int.from_bytes(self.push.decode(SENDER_PRIVATE), "big"), ec.SECP256R1())
        body = self.push.encrypt(PLAIN, self.push.decode(RECEIVER_PUBLIC), self.push.decode(AUTH),
                                 sender, self.push.decode(SALT))
        self.assertEqual(self.push.encode(body), BODY)

    def test_key_is_kept_and_signature_verifies(self) -> None:
        key = self.push.private_key()
        self.assertEqual(self.push.public_bytes(self.push.private_key()), self.push.public_bytes(key))
        header = self.push.authorization(APPLE, key)
        token, public = header.removeprefix("vapid t=").split(", k=")
        head, claims, signature = token.split(".")
        raw = self.push.decode(signature)
        key.public_key().verify(utils.encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                                f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
        claims = json.loads(self.push.decode(claims))
        self.assertEqual(claims["aud"], "https://web.push.apple.com")
        self.assertLessEqual(claims["exp"] - time.time(), 24 * 3600)
        self.assertEqual(self.push.decode(public), self.push.public_bytes(key))


class SendTest(Base):
    def setUp(self) -> None:
        super().setUp()
        PushService.received = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), PushService)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def device(self, status: int | str, lang: str = "ja") -> str:
        """登録の検査を通さずに、偽の配信先を登録する。"""
        _, public, auth = self.receiver()
        url = f"http://127.0.0.1:{self.server.server_port}/{status}/{len(self.redis.hashes)}"
        name = f"{self.push.PREFIX}:{len(self.redis.hashes)}"
        self.redis.hset(name, mapping={"endpoint": url, "p256dh": public, "auth": auth, "lang": lang})
        return name

    def test_message_is_readable_by_the_device_in_its_language(self) -> None:
        private, public, auth = self.receiver()
        self.redis.hset(f"{self.push.PREFIX}:x", mapping={
            "endpoint": f"http://127.0.0.1:{self.server.server_port}/201", "p256dh": public, "auth": auth, "lang": "en"})
        self.events.add(self.redis, "completed", "題名", "https://x/1")
        self.push.deliver_pending(self.redis)
        ((_, headers, body),) = PushService.received
        self.assertEqual((headers["Content-Encoding"], headers["Ttl"]), ("aes128gcm", "86400"))
        # 端末の側で、同じ手順で復号する
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        salt, sent, cipher = body[:16], body[21:21 + body[20]], body[21 + body[20]:]
        shared = private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sent))
        secret = self.push._hkdf(self.push.decode(auth), shared, b"WebPush: info\0" + self.push.decode(public) + sent, 32)
        plain = AESGCM(self.push._hkdf(salt, secret, b"Content-Encoding: aes128gcm\0", 16)).decrypt(
            self.push._hkdf(salt, secret, b"Content-Encoding: nonce\0", 12), cipher, None)
        self.assertEqual(json.loads(plain[:-1]), {"title": "Download complete", "body": "題名", "url": "/?tab=jobs"})
        self.assertEqual(self.queued(), [])

    def test_gone_devices_are_removed_and_redirects_are_not_followed(self) -> None:
        kept, gone404, gone410, moved = self.device(201), self.device(404), self.device(410), self.device(307)
        self.events.add(self.redis, "failed", "t", "u")
        self.push.deliver_pending(self.redis)
        self.assertEqual({k for k in self.redis.hashes if k.startswith(self.push.PREFIX)}, {kept, moved})
        self.assertNotIn("/201/redirected", [p for p, _, _ in PushService.received])
        self.assertEqual((len(PushService.received), self.queued()), (4, []))
        self.assertNotIn(gone404, self.redis.hashes)
        self.assertNotIn(gone410, self.redis.hashes)

    def test_unreachable_is_retried_later_only_for_that_device(self) -> None:
        self.device(201)
        down = self.device(503)
        self.events.add(self.redis, "completed", "t", "u")
        self.push.deliver_pending(self.redis)
        (event,) = map(json.loads, self.redis.lrange(self.events.KEY, 0, -1))
        self.assertEqual(event["to"], [down])
        self.push.deliver_pending(self.redis)   # 時間になるまで送らない
        self.assertEqual(len(PushService.received), 2)
        with mock.patch.object(self.push.time, "time", return_value=event["after"] + 1), \
                mock.patch.object(self.push, "post", side_effect=OSError("no network")) as post:
            self.push.deliver_pending(self.redis)
        self.assertEqual(post.call_count, 1)
        with mock.patch.object(self.push.time, "time", return_value=event["at"] + 86401):
            self.push.deliver_pending(self.redis)
        self.assertEqual(self.queued(), [], "1 日で捨てる")

    def test_each_device_receives_only_the_chosen_kinds(self) -> None:
        no_completed, no_failed, both = self.device(201), self.device(201), self.device(201)
        self.redis.hset(no_completed, mapping={"completed": "0"})
        self.redis.hset(no_failed, mapping={"failed": "0"})
        paths = {name: self.redis.hget(name, "endpoint") for name in (no_completed, no_failed, both)}
        for kind, skipped in (("completed", no_completed), ("failed", no_failed), ("login", no_failed)):
            PushService.received.clear()
            self.events.add(self.redis, kind, "t", "u")
            self.push.deliver_pending(self.redis)
            self.assertEqual(sorted(p for p, _, _ in PushService.received),
                             sorted(url.split(str(self.server.server_port))[1] for n, url in paths.items() if n != skipped), kind)

    def test_events_without_devices_are_dropped(self) -> None:
        self.events.add(self.redis, "completed", "t", "u")
        self.push.deliver_pending(self.redis)
        self.assertEqual(self.queued(), [])


class HistoryTest(Base):
    def setUp(self) -> None:
        super().setUp()
        self.client = self.api.app.test_client()

    def history(self) -> list:
        return [(i["kind"], i["title"]) for i in self.client.get("/push/history").json["items"]]

    def test_is_recorded_without_devices_newest_first(self) -> None:
        self.assertEqual(self.history(), [])
        self.events.add(self.redis, "completed", "一", "u")
        self.events.add(self.redis, "login", "", "https://x/2")
        self.push.deliver_pending(self.redis)
        self.assertEqual(self.history(), [("login", "https://x/2"), ("completed", "一")])

    def test_old_items_are_removed(self) -> None:
        now = self.events.time.time()
        with mock.patch.object(self.events.time, "time", return_value=now - self.events.HISTORY_AGE - 1):
            self.events.add(self.redis, "completed", "古い", "u")
        self.assertEqual(self.history(), [], "読むときにも除く")
        self.events.add(self.redis, "failed", "新しい", "u")
        self.assertEqual(self.redis.llen(self.events.HISTORY_KEY), 1)
        self.assertEqual(self.history(), [("failed", "新しい")])

    def test_is_separate_from_job_records(self) -> None:
        self.events.add(self.redis, "completed", "残る", "u")
        self.assertEqual(self.client.delete("/jobs?status=completed").status_code, 200)
        self.assertEqual(self.history(), [("completed", "残る")])


class SetupInfoTest(Base):
    def test_docker_gives_only_the_platform_and_no_certificate(self) -> None:
        client = self.api.app.test_client()
        self.assertEqual(client.get("/setup/info").json, {"platform": "docker"})
        self.assertEqual(client.get("/setup/ca.crt").status_code, 404)


class SubscriptionTest(Base):
    def setUp(self) -> None:
        super().setUp()
        self.client = self.api.app.test_client()
        _, self.public, self.auth = self.receiver()

    def body(self, endpoint: object, **keys: object) -> dict:
        return {"endpoint": endpoint, "keys": {"p256dh": self.public, "auth": self.auth, **keys}, "lang": "ja"}

    def test_register_overwrite_and_remove(self) -> None:
        for endpoint in (APPLE, "https://fcm.googleapis.com/fcm/send/a", "https://updates.push.services.mozilla.com/wpush/v2/a",
                         "https://wns2-par02p.notify.windows.com/w/?token=a", APPLE):
            r = self.client.post("/push/subscriptions", json=self.body(endpoint))
            self.assertEqual(r.status_code, 201, endpoint)
        self.assertEqual(len(self.redis.hashes), 4)
        for _ in range(2):
            self.assertEqual(self.client.delete("/push/subscriptions", json={"endpoint": APPLE}).status_code, 200)
        self.assertEqual(len(self.redis.hashes), 3)
        key = self.client.get("/push/key").json["key"]
        self.assertEqual(len(self.push.decode(key)), 65)

    def test_other_destinations_are_refused_without_connecting(self) -> None:
        bad = ["http://web.push.apple.com/a", "https://192.168.1.1/a", "https://localhost/a", "https://redis:6379/",
               "https://web.push.apple.com.evil.example/a", "https://evilpush.apple.com/a",
               "https://web.push.apple.com@192.168.1.1/a", "https://192.168.1.1\\@web.push.apple.com/a",
               "https://web.push.apple.com:8443/a", "https://[::1]/a", "https://web.push.apple.com/a b", "", 1, None]
        with mock.patch.object(self.push, "post") as post, mock.patch("socket.create_connection") as connect:
            for endpoint in bad:
                r = self.client.post("/push/subscriptions", json=self.body(endpoint))
                self.assertEqual(r.status_code, 400, endpoint)
        post.assert_not_called()
        connect.assert_not_called()
        self.assertEqual(self.redis.hashes, {})

    def test_chosen_kinds_are_saved(self) -> None:
        def saved() -> list:
            (values,) = self.redis.hashes and [self.redis.hgetall(k) for k in self.redis.hashes]
            return [values["completed"], values["failed"]]
        self.client.post("/push/subscriptions", json=self.body(APPLE))
        self.assertEqual(saved(), ["1", "1"])
        self.client.post("/push/subscriptions", json={**self.body(APPLE), "completed": False, "failed": True})
        self.assertEqual(saved(), ["0", "1"])

    def test_invalid_keys_are_refused(self) -> None:
        for keys in ({"p256dh": "AAAA"}, {"auth": "AAAA"}, {"p256dh": None}):
            self.assertEqual(self.client.post("/push/subscriptions", json=self.body(APPLE, **keys)).status_code, 400, keys)
        for body in (None, [], {"endpoint": APPLE}):
            self.assertEqual(self.client.post("/push/subscriptions", json=body).status_code, 400, body)
        self.assertEqual(self.client.delete("/push/subscriptions", json={}).status_code, 400)


class IntakeEventTest(Base):
    def test_failed_analysis_is_notified_once(self) -> None:
        intakes = sys.modules["intakes"]
        first = intakes.add(self.redis, {"url": "https://x/1"})
        intakes.fail(self.redis, first, "ERROR: boom")
        second = intakes.add(self.redis, {"url": "https://x/2"})
        intakes.fail(self.redis, second, "ERROR: login", "login_required")
        intakes.add(self.redis, {"url": "https://x/3"})
        intakes.recover(self.redis)   # 解析の途中で再起動した
        self.assertEqual(self.queued(), [("failed", "https://x/1"), ("login", "https://x/2"), ("failed", "https://x/3")])


class JobEventTest(unittest.TestCase):
    """worker と dispatcher が積む出来事。"""

    def setUp(self) -> None:
        os.environ["DOWNLOAD_DIR"] = tempfile.mkdtemp()
        self.redis = FakeRedis()
        self.m = load_service("worker", tempfile.mkdtemp(), self.redis)
        self.key = sys.modules["push_events"].KEY

    def queued(self) -> list[tuple[str, str]]:
        return [(e["kind"], e["text"]) for e in map(json.loads, self.redis.lrange(self.key, 0, -1))]

    def run_job(self, result: tuple[bool, str]) -> None:
        with mock.patch.object(self.m, "run_yt_dlp", return_value=result):
            self.m.run_once("w1", threading.Event())

    def add(self, job_id: str, **extra: object) -> None:
        self.redis.rpush("ytdlp:queue", json.dumps(
            {"id": job_id, "url": f"https://x/{job_id}", "options": [], "filename": job_id + "-title", **extra}))

    def test_one_notification_per_completed_video(self) -> None:
        for job_id in ("a", "b", "c"):
            self.add(job_id)
            self.run_job((True, "ok"))
        self.assertEqual(self.queued(), [("completed", f"{i}-title") for i in "abc"])

    def test_url_is_shown_when_there_is_no_title(self) -> None:
        self.add("a", filename="a")
        self.run_job((True, "ok"))
        self.assertEqual(self.queued(), [("completed", "https://x/a")])

    def test_failure_is_notified_only_after_the_last_retry(self) -> None:
        self.add("a")
        for attempt in range(self.m.RETRY_COUNT):
            self.assertEqual(self.queued(), [], attempt)
            self.run_job((False, "ERROR: boom"))
        self.assertEqual(self.queued(), [("failed", "a-title")])

    def test_login_required_is_notified_at_once(self) -> None:
        self.add("a")
        self.run_job((False, "ERROR: [x] Sign in to confirm your age"))
        self.assertEqual(self.queued(), [("login", "a-title")])

    def test_interruption_by_stop_is_not_notified(self) -> None:
        key = "ytdlp:jobs:in_progress:a"
        self.redis.hset(key, mapping={"worker_id": "w1", "failed_count": "4"})
        self.m.jobs.mark_interrupted(self.redis, key, consume_retry=False, reason="stop", ttl=100)
        self.assertEqual(self.queued(), [])

    def test_reclaimed_job_without_retries_left_is_notified(self) -> None:
        for job_id, count in (("a", "4"), ("b", "0")):
            self.redis.hset(f"ytdlp:jobs:in_progress:{job_id}", mapping={
                "worker_id": "dead", "failed_count": count, "url": "u", "filename": job_id + "-title"})
        self.m.jobs.reclaim_stale(self.redis, inprogress_stale=1, ttl=100, retry_count=5)
        self.assertEqual(self.queued(), [("failed", "a-title")])

    def test_failure_to_queue_does_not_change_the_result(self) -> None:
        self.add("a")
        with mock.patch.object(self.redis, "rpush", side_effect=OSError("down")):
            self.run_job((True, "ok"))
        self.assertIn("ytdlp:jobs:completed:a", self.redis.hashes)


if __name__ == "__main__":
    unittest.main()
