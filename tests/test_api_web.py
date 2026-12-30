"""操作画面のための API: サイトの設定、解析を待たない受け付け、状況の一覧。"""
from __future__ import annotations

import base64
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import FakeRedis, is_private, load_service
from PIL import Image

JOB = {"id": "a-1", "url": "https://x.example/1", "options": [], "filename": "題名", "savedir": None}
NICO = "https://www.nicovideo.jp/watch/sm9"
BILI = "https://www.bilibili.com/ja/video/BV1/"
MODULE = {"version": 1, "steps": [{"hosts": ["www.bilibili.com"], "path": "/ja/{rest+}", "set_path": "/my/{rest}",
                                   "options": ["--no-mtime"]}]}


def pack(module: object) -> str:
    return base64.b64encode(json.dumps(module).encode()).decode()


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
        return mock.patch.object(self.m.probe, "probe_and_build_jobs", **kw)

    def jobs(self) -> list[dict]:
        r = self.client.get("/jobs")
        self.assertEqual(r.status_code, 200)
        return r.json["jobs"]

    def login(self, name: str) -> None:
        (Path(self.dir) / f"{name}.txt").write_bytes(b"# Netscape\nTOPSECRETVALUE\n")


class SettingsTest(Base):
    def site(self, name: str) -> dict:
        return next(s for s in self.client.get("/settings").json["sites"] if s["name"] == name)

    def test_initial_list_has_presets_and_initial_settings(self) -> None:
        r = self.client.get("/settings")
        initial = {"options": "--format bv*+ba/best --merge-output-format mp4", "savedir": "", "namefield": "%(title)s [%(id)s]"}
        self.assertEqual((r.json["initial"], r.json["default"]), (initial, {**initial, "module": None}))
        root = Path(__file__).resolve().parent.parent
        for other in ("tests/e2e/fake_web.py", "services/windows/src/login_check.py"):
            self.assertIn(f"INITIAL = {json.dumps(initial)}\n", (root / other).read_text(encoding="utf-8"),
                          f"{other} の応答と同じ")
        self.assertEqual(self.client.put("/settings/default", json=initial).status_code, 200, "そのまま保存できる")
        self.assertEqual([s["name"] for s in r.json["sites"]], ["youtube", "niconico", "instagram", "x", "bilibili"])
        self.assertEqual(self.site("niconico"), {
            "name": "niconico", "label": "ニコニコ", "domains": ["nicovideo.jp", "nico.ms"], **initial, "module": None, "standard_module": None,
            "preset": True, "login": "missing", "login_at": None, "relogin_required": False, "updated_at": None,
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
        self.assertEqual((s["options"], s["savedir"], s["namefield"]), ("-f best", "a_b", "%(title)s [%(id)s]"), "保存した空欄は規定値になる")
        self.assertEqual(s["domains"], ["www.example.com", "xn--wgv71a119e.jp"])
        self.assertEqual((s["preset"], s["login"], s["start_url"]), (False, "missing", None))
        self.assertEqual(self.client.get("/settings").json["default"]["options"], "--no-mtime")
        self.assertTrue(is_private(saved / "sites.json"))

    def test_module_setting(self) -> None:
        standard = self.m.site_modules.STANDARD["bilibili"]
        path = self.m.site_settings.SETTINGS_DIR / "sites.json"
        body = {"domains": ["bilibili.com"], "options": "-f best"}
        self.assertEqual((self.site("bilibili")["module"], self.site("bilibili")["standard_module"]), (standard, standard))
        self.assertIn("User-Agent:yt-dlp", json.dumps(self.site("bilibili")["module"]))
        # 前の版で保存した設定には module が無い
        path.write_text(json.dumps({"sites": {"bilibili": body}}))
        self.assertEqual((self.site("bilibili")["module"], self.site("bilibili")["options"]), (standard, "-f best"))
        for module in (MODULE, {"version": 1, "steps": []}):
            self.assertEqual(self.client.put("/settings/sites/bilibili", json={**body, "module": pack(module)}).status_code, 200)
            self.assertEqual((self.site("bilibili")["module"], self.site("bilibili")["standard_module"]), (module, standard))
        r = self.client.put("/settings/sites/bilibili", json={**body, "module": pack({"version": 9})})
        self.assertEqual((r.status_code, self.site("bilibili")["module"]), (400, {"version": 1, "steps": []}), "前の設定を残す")
        for raw in (pack(standard), ""):
            self.client.put("/settings/sites/bilibili", json={**body, "module": raw})
            self.assertNotIn("module", json.loads(path.read_text())["sites"]["bilibili"], "標準の写しを残さない")
            self.assertEqual(self.site("bilibili")["module"], standard)
        self.client.put("/settings/default", json={"module": pack(MODULE)})
        self.assertEqual(self.client.get("/settings").json["default"]["module"], MODULE)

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
            self.redis.delete(*self.redis.hashes)
            with self.probe(side_effect=error):
                self.send()
                self.held.run()
            (j,) = self.jobs()
            self.assertEqual((j["status"], j["error"], j["error_code"]), ("failed", expected, ""))
            self.assertIsNotNone(j["finished_at"])
        self.redis.delete(*self.redis.hashes)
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

        def probe(url: str, *_a: object, **_kw: object) -> list[dict]:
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


class ModuleTest(Base):
    """依頼のモジュールが、どの経路でも解析とジョブに引き継がれる。"""

    def commands(self, body: dict, path: str) -> tuple[list[list[str]], list[dict]]:
        """送って解析まで進め、実行した yt-dlp のコマンドと、積まれたジョブを返す。"""
        self.redis.delete("ytdlp:queue")
        done = json.dumps({"id": "BV1", "title": "t", "webpage_url": body["url"]})
        with mock.patch("ytdlp_process.run", return_value=done) as run:
            r = self.client.post(path, json=body)
            self.assertIn(r.status_code, (200, 202), r.text)
            if path == "/schedule":
                self.assertNotIn("module", self.client.get("/schedule").json[0])
                r = self.client.post("/download/scheduled", json={"async": body.get("async", False)})
                self.assertIn(r.status_code, (200, 202), r.text)
            self.held.run()
        return [c.args[0] for c in run.call_args_list], [json.loads(j) for j in self.redis.lists["ytdlp:queue"]]

    def test_every_route_uses_the_module(self) -> None:
        for path in ("/download", "/schedule"):
            for is_async in (False, True):
                body = {"url": BILI, "options": "--add-headers User-Agent:mine", "async": is_async}
                with self.subTest(path=path, is_async=is_async):
                    (cmd,), (job,) = self.commands(body, path)
                    self.assertEqual(cmd[-1], "https://www.bilibili.com/video/BV1/")
                    self.assertLess(cmd.index("User-Agent:yt-dlp"), cmd.index("User-Agent:mine"), "利用者の指定が後")
                    self.assertNotIn("module", job, "標準は、実行のときのものを使う")
                    (cmd,), (job,) = self.commands({**body, "module": pack(MODULE)}, path)
                    self.assertEqual(cmd[-1], "https://www.bilibili.com/my/video/BV1/")
                    self.assertIn("--no-mtime", cmd)
                    self.assertNotIn("User-Agent:yt-dlp", cmd)
                    self.assertEqual((job["module"], job["module_url"]), (MODULE, BILI))

    def test_failed_intake_is_retried_with_the_module(self) -> None:
        with self.probe(side_effect=RuntimeError("boom")):
            self.client.post("/download", json={"url": BILI, "module": pack(MODULE), "async": True})
            self.held.run()
        self.assertEqual(self.jobs()[0]["status"], "failed")
        with self.probe(return_value=[JOB]) as probe:
            self.client.post("/download/retry", json={"ids": [self.jobs()[0]["id"]]})
            self.held.run()
        self.assertEqual(probe.call_args.kwargs, {"module": MODULE})

    def test_record_of_older_version_uses_standard(self) -> None:
        self.redis.hset("ytdlp:intakes:old", mapping={
            "status": "failed", "url": BILI, "options": "[]", "savedir": "", "namefield": "", "auth_profile": "",
            "created_at": "1"})
        self.assertIsNone(self.m.intakes.load(self.redis, "old")["module"])

    def test_invalid_module_is_rejected(self) -> None:
        bad = {"version": 1, "steps": [{"hosts": ["a.example"], "path": "/{rest+}", "options": ["--exec", "id"]}]}
        with mock.patch("ytdlp_process.run") as run:
            for path in ("/download", "/schedule"):
                for raw in ("***", 1, pack(bad)):
                    r = self.client.post(path, json={"url": BILI, "module": raw})
                    self.assertEqual(r.status_code, 400, (path, raw))
            self.assertEqual(self.redis.lists, {})
            self.redis.rpush("ytdlp:requests", json.dumps({"url": BILI, "options": [], "module": bad}))
            r = self.client.post("/download/scheduled", json={})
        run.assert_not_called()
        self.assertEqual((r.json["count"], r.json["failed"]), ("0", "1"))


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

    def test_progress_is_returned_only_while_running(self) -> None:
        progress = {"stage": "video", "percent": 62.1, "downloaded": 1477319, "speed": 8400000, "eta": 24}
        value = json.dumps(progress)
        self.record("in_progress", "run", created_at="300", progress=value)
        self.record("in_progress", "starting", created_at="250", progress="")
        self.record("completed", "done", created_at="200", progress=value)
        self.record("failed", "bad", created_at="100", failed_count="1", progress=value)
        self.assertEqual({j["id"]: j["progress"] for j in self.jobs()},
                         {"run": progress, "starting": None, "done": None, "bad": None})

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

    def test_remove_finished_records(self) -> None:
        self.record("completed", "done")
        self.record("failed", "bad/1:x", failed_count="2")
        self.redis.hset("ytdlp:intakes:in1", mapping={"status": "failed", "url": NICO})
        for key, owner in (("n1", "done"), ("n2", "other")):
            self.redis.set(f"ytdlp:names:{key}", owner)
        for job_id in ("done", "bad%2F1:x", "in1"):
            r = self.client.delete(f"/jobs/{job_id}")
            self.assertEqual((r.status_code, r.json), (200, {"message": "Removed."}), job_id)
            self.assertEqual(self.client.delete(f"/jobs/{job_id}").status_code, 404)
        self.assertEqual(self.client.get("/jobs").json["counts"], {})
        # 自分のファイル名の予約だけを解く
        self.assertEqual(self.redis.strings, {"ytdlp:names:n2": "other"})

    def test_unfinished_is_not_removed(self) -> None:
        self.redis.hset("ytdlp:intakes:probing", mapping={"status": "probing", "url": NICO})
        self.redis.rpush("ytdlp:queue", json.dumps({**JOB, "id": "q"}))
        self.redis.rpush("ytdlp:processing:w", json.dumps({**JOB, "id": "taken"}))
        self.record("in_progress", "run")
        self.record("failed", "again", error_code="interrupted")
        # 状態が移る途中で、前後の記録が両方ある
        self.record("in_progress", "moving")
        self.record("completed", "moving")
        before = json.dumps([self.redis.hashes, self.redis.lists])
        for job_id in ("probing", "q", "taken", "run", "again", "moving"):
            self.assertEqual(self.client.delete(f"/jobs/{job_id}").status_code, 409, job_id)
        self.assertEqual(json.dumps([self.redis.hashes, self.redis.lists]), before)

    def test_job_taken_by_worker_while_removing_is_kept(self) -> None:
        self.record("failed", "a", failed_count="1")
        real = self.redis.delete

        def taken_first(*keys: str) -> int:
            self.redis.renamenx("ytdlp:jobs:failed:a", "ytdlp:jobs:in_progress:a")
            return real(*keys)

        with mock.patch.object(self.redis, "delete", taken_first):
            self.assertEqual(self.client.delete("/jobs/a").status_code, 409)
        self.assertEqual(self.redis.hget("ytdlp:jobs:in_progress:a", "url"), "https://x.example/1")

    def test_remove_all_completed(self) -> None:
        for i in range(1050):
            self.record("completed", f"j{i}")
        self.redis.set("ytdlp:names:n", "j1049")
        self.record("failed", "bad", failed_count="1")
        self.record("in_progress", "run")
        for query in ("", "?status=failed", "?status="):
            self.assertEqual(self.client.delete(f"/jobs{query}").status_code, 400)
        self.assertEqual(self.client.get("/jobs").json["counts"]["completed"], 1050)
        r = self.client.delete("/jobs?status=completed")
        self.assertEqual((r.status_code, r.json["count"]), (200, 1050))
        self.assertEqual(self.client.get("/jobs").json["counts"], {"failed": 1, "in_progress": 1})
        self.assertEqual(self.redis.strings, {})
        self.assertEqual(self.client.delete("/jobs?status=completed").json["count"], 0)

    def test_records_are_kept_for_configured_time(self) -> None:
        self.assertEqual(self.client.get("/jobs").json["ttl"], 30 * 86400)
        with mock.patch.dict("os.environ", {"REDIS_TTL": "1209600"}):
            self.m = load_service("api", self.dir, self.redis)
        self.m.redis_client, self.m.EXECUTOR = self.redis, HeldExecutor()
        client = self.m.app.test_client()
        with mock.patch.object(self.redis, "expire") as expire:
            r = client.post("/download", json={"url": NICO, "async": True})
        expire.assert_called_once_with(f"ytdlp:intakes:{r.json['id']}", 1209600)
        self.assertEqual(client.get("/jobs").json["ttl"], 1209600)


class RerunTest(Base):
    def record(self, job_id: str, **kw: object) -> None:
        self.redis.hset(f"ytdlp:jobs:completed:{job_id}", mapping={
            "status": "completed", "url": NICO, "options": '["-x"]', "savedir": "d", "filename": "f",
            "output_name": "f_001", "module": json.dumps(MODULE), "module_url": BILI, "auth_profile": "",
            "thumbnail": "https://img.example/1.jpg", "failed_count": "0", "created_at": "100", **kw})

    def retry(self, body: object = None) -> int:
        r = self.client.post("/download/retry", json=body) if body is not None else self.client.post("/download/retry")
        self.assertEqual(r.status_code, 200)
        return r.json["count"]

    def test_completed_job_is_queued_again_with_same_contents(self) -> None:
        self.record("done")
        self.assertEqual(self.retry({"ids": ["done", "done"]}), 1)
        self.assertEqual(self.redis.hashes, {})
        job = json.loads(self.redis.lists["ytdlp:queue"][0])
        self.assertGreater(job.pop("created_at"), 100)
        self.assertEqual(job, {
            "id": "done", "url": NICO, "options": ["-x"], "savedir": "d", "filename": "f", "output_name": "f_001",
            "module": MODULE, "module_url": BILI, "auth_profile": "", "thumbnail": "https://img.example/1.jpg",
            "overwrite": True})
        self.assertEqual([(j["id"], j["status"], j["title"]) for j in self.jobs()], [("done", "queued", "f_001")])
        self.assertEqual(self.redis.published, [("ytdlp:events", "queued")])

    def test_second_call_does_not_queue_twice(self) -> None:
        self.record("done")
        self.assertEqual((self.retry({"ids": ["done"]}), self.retry({"ids": ["done"]})), (1, 0))
        self.assertEqual(len(self.redis.lists["ytdlp:queue"]), 1)

    def test_omitted_ids_leave_completed_records(self) -> None:
        self.record("done")
        self.assertEqual(self.retry(), 0)
        self.assertIn("ytdlp:jobs:completed:done", self.redis.hashes)
        self.assertNotIn("ytdlp:queue", self.redis.lists)

    def test_record_of_older_version_is_queued(self) -> None:
        self.redis.hset("ytdlp:jobs:completed:old", mapping={"status": "completed", "url": NICO, "filename": "f"})
        self.assertEqual(self.retry({"ids": ["old"]}), 1)
        job = json.loads(self.redis.lists["ytdlp:queue"][0])
        self.assertEqual((job["options"], job["module"], job["output_name"]), ([], None, ""))


class ThumbnailsTest(Base):
    def setUp(self) -> None:
        super().setUp()
        self.t = self.m.thumbnails
        self.box = self.m.THUMBNAILS
        self.box.executor = self.loads = HeldExecutor()

    def image(self, size: tuple[int, int] = (1280, 720), fmt: str = "PNG", mode: str = "RGBA") -> bytes:
        out = io.BytesIO()
        Image.new(mode, size, "red").save(out, fmt)
        return out.getvalue()

    def queue(self, *ids: str) -> None:
        self.redis.rpush("ytdlp:queue", *(json.dumps({**JOB, "id": i, "thumbnail": f"https://i.example/{i}"}) for i in ids))

    def files(self) -> list[str]:
        return [p.name for p in self.box.directory.iterdir()]

    def test_small_image_is_served_until_the_record_is_gone(self) -> None:
        self.queue("a", "b")
        with mock.patch.object(self.t, "fetch", return_value=self.image()) as fetch:
            self.assertEqual([j["thumbnail"] for j in self.jobs()], ["", ""], "取得を待たずに返す")
            self.jobs()
            self.loads.run()
            self.assertEqual(fetch.call_count, 2, "同じものを何度も取りに行かない")
        paths = {j["id"]: j["thumbnail"] for j in self.jobs()}
        r = self.client.get(paths["a"])
        self.assertEqual((r.status_code, r.mimetype), (200, "image/jpeg"))
        self.assertIn("private", r.headers["Cache-Control"])
        self.assertNotIn("no-cache", r.headers["Cache-Control"])
        with Image.open(io.BytesIO(r.data)) as image:
            self.assertEqual(image.size, (320, 180))
        r.close()   # Windows では、開いている間は消せない
        # 置き場の外は読めない (/jobs/<id> の形になり、GET は受け付けない)
        self.assertEqual(self.client.get("/jobs/thumbnails/..%2Fmain.py").status_code, 405)

        # 状態が進んでも残り、記録が消えたものだけが消える
        self.redis.delete("ytdlp:queue")
        for status in ("in_progress", "failed", "completed"):
            self.redis.hset(f"ytdlp:jobs:{status}:a", mapping={"status": status, "url": "u"})
            self.box.prune(self.redis)
            self.assertEqual(self.files(), [paths["a"].rpartition("/")[2]])
            self.redis.delete(f"ytdlp:jobs:{status}:a")
        self.box.prune(self.redis)
        self.assertEqual((self.files(), self.box.names), ([], {}))
        self.assertEqual(self.client.get(paths["a"]).status_code, 404)

    def test_image_in_use_is_removed_later(self) -> None:
        """Windows では、送っている途中の画像は消せない。ほかの画像は消し、次の回でもう一度消す。"""
        for job_id in ("a", "b"):
            (self.box.directory / f"{job_id}.jpg").write_bytes(b"x")
            self.box.names[job_id] = f"{job_id}.jpg"
        unlink = Path.unlink

        def in_use(path: Path, **kwargs: bool) -> None:
            if path.name == "a.jpg":
                raise PermissionError
            unlink(path, **kwargs)

        with mock.patch.object(Path, "unlink", in_use):
            self.box.prune(self.redis)
        self.assertEqual((self.files(), self.box.names), (["a.jpg"], {"a": "a.jpg"}))
        self.box.prune(self.redis)
        self.assertEqual((self.files(), self.box.names), ([], {}))

    def test_job_just_taken_from_the_queue_keeps_its_image(self) -> None:
        self.box.names["a"] = ""
        self.redis.rpush("ytdlp:processing:w", json.dumps({"id": "a"}), "broken")
        self.box.prune(self.redis)
        self.assertIn("a", self.box.names)

    def test_record_gone_while_loading_leaves_no_file(self) -> None:
        self.queue("a")
        self.jobs()
        self.redis.delete("ytdlp:queue")
        self.box.prune(self.redis)
        with mock.patch.object(self.t, "fetch", return_value=self.image()):
            self.loads.run()
        self.assertEqual(self.files(), [])

    def test_failure_is_not_repeated_and_list_still_works(self) -> None:
        self.queue("a")
        with mock.patch.object(self.t, "fetch", return_value=b"<html>") as fetch:
            for _ in range(2):
                self.assertEqual(self.jobs()[0]["thumbnail"], "")
                self.loads.run()
        self.assertEqual((fetch.call_count, self.files()), (1, []))

    def test_restart_clears_old_images(self) -> None:
        (self.box.directory / "old.jpg").write_bytes(b"x")
        self.t.Thumbnails(self.box.directory)
        self.assertEqual(self.files(), [])

    def test_private_addresses_are_refused(self) -> None:
        for host in ("127.0.0.1", "192.168.0.1", "[::1]", "169.254.169.254", "172.18.0.2"):
            with self.assertRaises(ValueError):
                self.t.fetch(f"http://{host}/a.jpg")
        with self.assertRaises(ValueError):
            self.t.fetch("file:///etc/passwd")
        with self.assertRaises(ValueError):
            self.t._Redirects().redirect_request(None, None, 302, "", {}, "http://127.0.0.1/")  # noqa: SLF001

    def test_image_formats(self) -> None:
        for fmt, mode in (("JPEG", "RGB"), ("JPEG", "CMYK"), ("WEBP", "RGB"), ("GIF", "P"), ("PNG", "LA")):
            with self.subTest(fmt=fmt, mode=mode):
                self.assertTrue(self.t.shrink(self.image((90, 160), fmt, mode)).startswith(b"\xff\xd8"))

    def test_url_is_chosen_from_probe_result(self) -> None:
        def pick(*widths: int | None, **kw: object) -> str:
            return self.t.pick_url({"thumbnails": [{"url": f"https://i/{w}", "width": w} for w in widths], **kw})

        self.assertEqual(pick(1280, 168, 246, 336), "https://i/246", "足りる大きさのうち最も小さいもの")
        self.assertEqual(pick(100, None, thumbnail="https://i/main"), "https://i/main")
        self.assertEqual(pick(100, 120), "https://i/120")
        self.assertEqual((self.t.pick_url({}), self.t.pick_url({"thumbnail": "file:///x"})), ("", ""))
        out = json.dumps({"id": "v", "title": "t", "webpage_url": "https://x/v", "thumbnail": "https://i/t"})
        with mock.patch("ytdlp_process.run", return_value=out):
            self.assertEqual(self.m.probe.probe_and_build_jobs("u", [], None, None)[0]["thumbnail"], "https://i/t")


if __name__ == "__main__":
    unittest.main()
