"""操作画面のための API: サイトの設定、解析を待たない受け付け、状況の一覧。"""
from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import FakeRedis, load_service

JOB = {"id": "a-1", "url": "https://x.example/1", "options": [], "filename": "題名", "savedir": None}
NICO = "https://www.nicovideo.jp/watch/sm9"


class HeldExecutor:
    """渡された処理をためておき、run() で動かす。解析の途中の状態を確かめるため。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def submit(self, fn: object, *args: object) -> None:
        self.calls.append((fn, args))

    def run(self) -> None:
        calls, self.calls = self.calls, []
        for fn, args in calls:
            fn(*args)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.mkdtemp()
        self.redis = FakeRedis()
        self.m = load_service("api", self.dir, self.redis)
        self.m.redis_client = self.redis
        self.m.EXECUTOR = self.held = HeldExecutor()
        self.client = self.m.app.test_client()

    def probe(self, **kw: object):  # noqa: ANN202
        return mock.patch.object(self.m.function, "probe_and_build_jobs", **kw)

    def jobs(self) -> list[dict]:
        r = self.client.get("/jobs")
        self.assertEqual(r.status_code, 200)
        return r.json["jobs"]

    def login(self, name: str) -> None:
        (Path(self.dir) / f"{name}.txt").write_bytes(b"# Netscape\nTOPSECRETVALUE\n")


class SettingsTest(Base):
    def site(self, name: str) -> dict:
        return next(s for s in self.client.get("/settings").json["sites"] if s["name"] == name)

    def test_initial_list_has_presets_and_empty_settings(self) -> None:
        r = self.client.get("/settings")
        self.assertEqual(r.json["default"], {"options": "", "savedir": "", "namefield": ""})
        self.assertEqual([s["name"] for s in r.json["sites"]], ["youtube", "niconico", "instagram", "x", "bilibili"])
        self.assertEqual(self.site("niconico"), {
            "name": "niconico", "label": "ニコニコ", "domains": ["nicovideo.jp", "nico.ms"], "options": "",
            "savedir": "", "namefield": "", "preset": True, "login": "missing", "updated_at": None,
            "start_url": "https://account.nicovideo.jp/login"})

    def test_saved_settings_survive_restart(self) -> None:
        body = {"options": " -f  best ", "savedir": "a/b", "namefield": " ", "domains": [" WWW.Example.com ", "日本語.jp"]}
        self.assertEqual(self.client.put("/settings/sites/new", json=body).status_code, 200)
        self.assertEqual(self.client.put("/settings/default", json={"options": "--no-mtime"}).status_code, 200)
        saved = self.m.site_settings.SETTINGS_DIR
        self.m = load_service("api", self.dir, self.redis)
        self.m.site_settings.SETTINGS_DIR = saved
        self.client = self.m.app.test_client()
        s = self.site("new")
        self.assertEqual((s["options"], s["savedir"], s["namefield"]), ("-f best", "a_b", ""))
        self.assertEqual(s["domains"], ["www.example.com", "xn--wgv71a119e.jp"])
        self.assertEqual((s["preset"], s["login"], s["start_url"]), (False, "missing", None))
        self.assertEqual(self.client.get("/settings").json["default"]["options"], "--no-mtime")
        self.assertEqual((saved / "sites.json").stat().st_mode & 0o777, 0o600)

    def test_same_name_is_merged_and_cookie_is_hidden(self) -> None:
        self.m.cookies.add_history("nico", "https://nico.example/", ["nico.example"])
        self.login("nico")
        self.client.put("/settings/sites/nico", json={"domains": ["other.example"], "savedir": "s"})
        r = self.client.get("/settings")
        self.assertEqual([s["name"] for s in r.json["sites"]].count("nico"), 1)
        s = self.site("nico")
        self.assertEqual((s["domains"], s["login"], s["start_url"]), (["other.example"], "valid", "https://nico.example/"))
        self.assertIsNotNone(s["updated_at"])
        self.assertNotIn("TOPSECRETVALUE", r.text)
        self.m.cookies.mark_expired(self.redis, "nico")
        self.assertEqual(self.site("nico")["login"], "expired")

    def test_invalid_settings_keep_previous(self) -> None:
        ok = {"domains": ["example.com"], "options": "-f best"}
        self.client.put("/settings/sites/s", json=ok)
        bad = [{**ok, "options": "--exec x"}, {**ok, "savedir": ".."}, {**ok, "namefield": 1}, {**ok, "domains": []},
               {**ok, "domains": [""]}, {**ok, "domains": ["https://example.com/"]}, {**ok, "domains": "example.com"},
               {"options": "-f best"}, [1]]
        for body in bad:
            r = self.client.put("/settings/sites/s", json=body)
            self.assertEqual(r.status_code, 400, body)
            self.assertTrue(r.json["message"])
        self.assertEqual(self.client.put("/settings/sites/s", data="{").status_code, 400)
        self.assertEqual(self.client.put("/settings/sites/a.b", json=ok).status_code, 400)
        r = self.client.put("/settings/default", json={"options": "--exec x"})
        self.assertEqual((r.status_code, r.json["message"]), (400, "Option --exec is not allowed."))
        self.assertEqual(self.site("s")["options"], "-f best")

    def test_delete(self) -> None:
        self.client.put("/settings/sites/s", json={"domains": ["example.com"]})
        self.assertEqual(self.client.delete("/settings/sites/s").status_code, 200)
        self.assertEqual(self.client.delete("/settings/sites/s").status_code, 404)
        self.assertEqual(self.client.delete("/settings/sites/youtube").status_code, 400)

    def test_broken_file_is_not_overwritten(self) -> None:
        path = self.m.site_settings.SETTINGS_DIR / "sites.json"
        path.write_text("{broken")
        self.assertEqual(self.client.get("/settings").status_code, 500)
        self.assertEqual(self.client.put("/settings/default", json={}).status_code, 500)
        self.assertEqual(path.read_text(), "{broken")

    def test_direct_download_ignores_settings(self) -> None:
        self.client.put("/settings/sites/youtube", json={"domains": ["youtube.com"], "options": "-f best", "savedir": "y"})
        with self.probe(return_value=[]) as probe:
            self.client.post("/download", json={"url": "https://www.youtube.com/watch?v=1"})
        self.assertEqual(probe.call_args.args[1:4], ([], None, None))


class IntakeTest(Base):
    def send(self, **body: object):  # noqa: ANN202
        return self.client.post("/download", json={"url": JOB["url"], "async": True, **body})

    def test_accept_then_becomes_job(self) -> None:
        with self.probe(return_value=[JOB]) as probe:
            r = self.send(options="-f best", savedir="d", namefield="n")
            self.assertEqual(r.status_code, 202)
            probe.assert_not_called()
            (j,) = self.jobs()
            self.assertEqual((j["id"], j["status"], j["url"], j["savedir"]), (r.json["id"], "probing", JOB["url"], "d"))
            self.held.run()
        self.assertEqual(probe.call_args.args, (JOB["url"], ["-f", "best"], "d", "n", None))
        self.assertFalse([k for k in self.redis.hashes if k.startswith("ytdlp:intakes")])
        self.assertIn(("ytdlp:events", "queued"), self.redis.published)
        (after,) = self.jobs()
        self.assertEqual((after["id"], after["status"], after["title"]), ("a-1", "queued", "題名"))
        self.assertEqual(after["created_at"], j["created_at"])

    def test_invalid_request_is_rejected_at_once(self) -> None:
        for body in ({"options": "--exec x"}, {"url": ""}, {"async": "yes"}):
            self.assertEqual(self.send(**body).status_code, 400, body)
        self.assertEqual((self.redis.hashes, self.held.calls), ({}, []))

    def test_without_async_is_unchanged(self) -> None:
        with self.probe(return_value=[JOB]):
            for extra in ({}, {"async": False}):
                r = self.client.post("/download", json={"url": JOB["url"], **extra})
                self.assertEqual((r.status_code, r.json), (200, {"message": "Request accepted."}))
        self.assertEqual(self.held.calls, [])

    def test_failure_reason(self) -> None:
        cases = [(RuntimeError("yt-dlp probe failed (rc=1): WARNING: w\nERROR: [x] gone\n"), "[x] gone"),
                 (RuntimeError("yt-dlp probe failed (rc=1): ERROR: [x] gone"), "[x] gone"),
                 (ValueError("Invalid namefield: missing keys a"), "Invalid namefield: missing keys a"),
                 (OSError("secret detail"), "サーバの内部でエラーが起きました。")]
        for error, expected in cases:
            self.redis.hashes.clear()
            with self.probe(side_effect=error):
                self.send()
                self.held.run()
            (j,) = self.jobs()
            self.assertEqual((j["status"], j["error"], j["error_code"]), ("failed", expected, ""))
            self.assertIsNotNone(j["finished_at"])
        self.redis.hashes.clear()
        with self.probe(return_value=[]):
            self.send()
            self.held.run()
        self.assertEqual(self.jobs()[0]["error"], "動画が見つかりませんでした。")

    def test_login_required_then_retry_uses_saved_login(self) -> None:
        with self.probe(side_effect=self.m.cookies.LoginRequiredError("ERROR: login required")):
            r = self.send(url=NICO, options="-f best")
            self.held.run()
        (j,) = self.jobs()
        self.assertEqual((j["status"], j["error_code"], j["auth_profile"]), ("failed", "login_required", "niconico"))
        self.login("niconico")
        with self.probe(return_value=[JOB]) as probe:
            r = self.client.post("/download/retry", json={"ids": [r.json["id"]]})
            self.assertEqual(r.json["count"], 1)
            self.assertEqual(self.jobs()[0]["status"], "probing")
            # 解析中のものをもう一度指示しても、二重に積まない
            self.assertEqual(self.client.post("/download/retry", json={"ids": [j["id"]]}).json["count"], 0)
            self.held.run()
        self.assertEqual(probe.call_args.args, (NICO, ["-f", "best"], None, None, "niconico"))
        self.assertEqual(len(self.redis.lists["ytdlp:queue"]), 1)

    def test_missing_profile_is_login_required(self) -> None:
        with self.probe(return_value=[JOB]) as probe:
            self.send(auth_profile="ghost")
            self.held.run()
            probe.assert_not_called()
        self.assertEqual((self.jobs()[0]["error_code"], self.jobs()[0]["auth_profile"]), ("login_required", "ghost"))

    def test_restart_marks_probing_as_failed(self) -> None:
        self.send()
        self.assertEqual(self.m.intakes.recover(self.redis), 1)
        (j,) = self.jobs()
        self.assertEqual((j["status"], j["error_code"]), ("failed", "interrupted"))
        self.assertIn("再起動", j["error"])
        self.held.calls.clear()
        self.assertEqual(self.client.post("/download/retry").json["count"], 1)   # 本文を省略すると、すべてが対象
        self.assertEqual(len(self.held.calls), 1)

    def test_scheduled_continues_after_login_required(self) -> None:
        for url in (NICO, "https://x.example/1", "https://x.example/2"):
            self.client.post("/schedule", json={"url": url, "savedir": "s"})
        self.redis.rpush("ytdlp:requests", "broken")

        def probe(url: str, *_a: object) -> list[dict]:
            if url == NICO:
                raise self.m.cookies.LoginRequiredError("login required")
            return [{**JOB, "id": url[-1]}]

        with self.probe(side_effect=probe):
            r = self.client.post("/download/scheduled", json={"count": 1, "async": True})
            self.assertEqual((r.status_code, r.json["count"], len(self.redis.lists["ytdlp:requests"])), (202, "1", 3))
            r = self.client.post("/download/scheduled", json={"count": "all", "async": True})
            self.assertEqual((r.status_code, r.json["count"], r.json["failed"]), (202, "2", "1"))
            self.assertEqual({j["status"] for j in self.jobs()}, {"probing"})
            self.held.run()
        self.assertNotIn("ytdlp:requests", self.redis.lists)
        self.assertEqual(self.redis.lists["ytdlp:requests:failed"], ["broken"])
        self.assertEqual(sorted(j["status"] for j in self.jobs()), ["failed", "queued", "queued"])

    def test_disallowed_stored_request_fails_with_reason(self) -> None:
        self.redis.rpush("ytdlp:requests", json.dumps({"url": "https://x/1", "options": ["--exec", "x"]}))
        with self.probe(return_value=[JOB]) as probe:
            self.client.post("/download/scheduled", json={"async": True})
            self.held.run()
            probe.assert_not_called()
        self.assertEqual(self.jobs()[0]["error"], "Option --exec is not allowed.")


class JobsTest(Base):
    def record(self, status: str, job_id: str, **kw: object) -> None:
        self.redis.hset(f"ytdlp:jobs:{status}:{job_id}", mapping={
            "status": status, "url": "https://x.example/1", "options": "[]", "savedir": "", "filename": job_id,
            "created_at": "100", "failed_count": "0", "auth_profile": "", **kw})

    def test_states_and_order(self) -> None:
        self.record("completed", "done", created_at="100", completed_at="150", output_name="done (1)")
        self.record("in_progress", "run", created_at="300")
        self.record("failed", "bad", created_at="200", failed_at="250", failed_count="2",
                    error="[debug] x\nERROR: boom\nERROR: boom\n")
        self.record("failed", "again", created_at="50", error_code="interrupted")
        self.redis.rpush("ytdlp:queue", json.dumps({**JOB, "id": "q", "created_at": 300}), "broken")
        self.redis.rpush("ytdlp:processing:w", json.dumps({**JOB, "id": "taken", "created_at": 400}))
        r = self.client.get("/jobs").json
        self.assertEqual([(j["id"], j["status"]) for j in r["jobs"]], [
            ("taken", "queued"), ("run", "in_progress"), ("q", "queued"), ("bad", "failed"),
            ("done", "completed"), ("again", "queued")])
        self.assertEqual(r["counts"], {"queued": 3, "in_progress": 1, "failed": 1, "completed": 1})
        by = {j["id"]: j for j in r["jobs"]}
        self.assertEqual((by["bad"]["error"], by["bad"]["failed_count"], by["bad"]["finished_at"]), ("boom", 2, 250))
        self.assertEqual((by["done"]["title"], by["done"]["finished_at"]), ("done (1)", 150))

    def test_completed_is_limited(self) -> None:
        for i in range(105):
            self.record("completed", f"j{i}", completed_at=str(1000 + i))
        r = self.client.get("/jobs").json
        self.assertEqual((len(r["jobs"]), r["counts"]["completed"]), (100, 105))
        self.assertNotIn("j4", {j["id"] for j in r["jobs"]})

    def test_secrets_are_not_returned(self) -> None:
        options = ["--video-password", "PW1", "--proxy=http://u:PW2@h", "--add-headers", "Authorization:PW3"]
        self.record("failed", "a", failed_count="1", options=json.dumps(options),
                    error=f"ERROR: PW1 via http://u:PW2@h/x PW3 {'x' * 500}")
        text = self.client.get("/jobs").text
        self.assertNotIn("PW", text)
        self.assertNotIn("options", text)
        self.assertLessEqual(len(self.jobs()[0]["error"]), 301)

    def test_login_saved_later_is_given_to_job(self) -> None:
        self.record("failed", "a", url=NICO, failed_count="1", error_code="login_required")
        self.assertEqual((self.jobs()[0]["status"], self.jobs()[0]["auth_profile"]), ("failed", "niconico"))
        self.client.post("/download/retry", json={"ids": ["a"]})
        self.assertEqual(self.jobs()[0]["status"], "failed", "ログインするまでは待つ")
        self.login("niconico")
        time.sleep(0.01)
        self.client.post("/download/retry", json={"ids": ["a"]})
        self.assertEqual(self.redis.hget("ytdlp:jobs:failed:a", "auth_profile"), "niconico")
        self.assertEqual(self.jobs()[0]["status"], "queued")


if __name__ == "__main__":
    unittest.main()
