import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import FakeRedis, load_service


class ApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.mkdtemp()
        self.redis = FakeRedis()
        self.m = load_service("api", self.dir, self.redis)
        self.m.redis_client = self.redis
        self.c = self.m.cookies
        self.client = self.m.app.test_client()
        (Path(self.dir) / "nico.txt").write_bytes(b"# Netscape\nTOPSECRETVALUE\n")

    def post(self, **body: object):  # noqa: ANN202
        return self.client.post("/download", json={"url": "https://x/1", **body})

    def test_login_required_without_profile(self) -> None:
        err = self.c.LoginRequiredError("login required")
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", side_effect=err):
            r = self.post()
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json["error"], "login_required")
        self.assertEqual(r.json["reason"], "cookie_missing")
        # ログイン要求では、更新確認の依頼も送らない (サーバ不調ではないため)
        self.assertEqual(self.redis.published, [])

    def test_login_required_marks_profile_expired(self) -> None:
        err = self.c.LoginRequiredError("login required")
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", side_effect=err):
            r = self.post(auth_profile="nico")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json["reason"], "cookie_expired")
        self.assertEqual(r.json["auth_profile"], "nico")
        self.assertEqual(self.c.profile_state(self.redis, "nico"), "expired")

    def test_expired_profile_short_circuits_then_revalidates(self) -> None:
        self.c.mark_expired(self.redis, "nico")
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", return_value=[]) as probe:
            r = self.post(auth_profile="nico")
            self.assertEqual(r.status_code, 401)
            probe.assert_not_called()
            # cookie を入れ直すと再び probe される
            p = Path(self.dir) / "nico.txt"
            os.utime(p, (time.time() + 10, time.time() + 10))
            r = self.post(auth_profile="nico")
            self.assertEqual(r.status_code, 200)
            probe.assert_called_once()

    def test_login_url_in_401(self) -> None:
        from urllib.parse import parse_qs, urlsplit
        self.c.BROWSER_UI_URL = "http://h:8080"
        err = self.c.LoginRequiredError("login required")
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", side_effect=err):
            r = self.post(auth_profile="nico")
        q = parse_qs(urlsplit(r.json["login_url"]).query)
        self.assertEqual(q, {"profile": ["nico"], "start_url": ["https://x/"]})
        # 未指定でも、開始 URL 入りの URL を返す
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", side_effect=err):
            r = self.post()
        self.assertEqual(parse_qs(urlsplit(r.json["login_url"]).query),
                         {"start_url": ["https://x/"]})

    def test_profiles_endpoint_login_url(self) -> None:
        self.c.BROWSER_UI_URL = "http://h:8080"
        r = self.client.get("/auth/profiles")
        self.assertEqual(r.json[0]["login_url"], "http://h:8080/?profile=nico")

    def post_url(self, url: str, **body: object):  # noqa: ANN202
        return self.client.post("/download", json={"url": url, **body})

    def test_auto_select_valid_profile(self) -> None:
        (Path(self.dir) / "niconico.txt").write_bytes(b"# Netscape\n")
        job = {"id": "a", "url": "u", "options": []}
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", return_value=[job]) as probe:
            r = self.post_url("https://www.nicovideo.jp/watch/sm9")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(probe.call_args.args[4], "niconico")
        # 明示指定が優先される
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", return_value=[job]) as probe:
            self.post_url("https://www.nicovideo.jp/watch/sm9", auth_profile="nico")
        self.assertEqual(probe.call_args.args[4], "nico")

    def test_auto_select_missing_or_expired_probes_without_cookie(self) -> None:
        job = {"id": "a", "url": "u", "options": []}
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", return_value=[job]) as probe:
            r = self.post_url("https://www.nicovideo.jp/watch/sm9")   # 未保存
        self.assertEqual((r.status_code, probe.call_args.args[4]), (200, None))
        (Path(self.dir) / "niconico.txt").write_bytes(b"x")
        os.utime(Path(self.dir) / "niconico.txt", (1000, 1000))
        self.c.mark_expired(self.redis, "niconico")
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", return_value=[job]) as probe:
            r = self.post_url("https://www.nicovideo.jp/watch/sm9")   # 失効中でも公開動画は取れる
        self.assertEqual((r.status_code, probe.call_args.args[4]), (200, None))

    def test_auto_select_login_required_reasons(self) -> None:
        self.c.BROWSER_UI_URL = "http://h:8080"
        err = self.c.LoginRequiredError("login required")
        url = "https://www.nicovideo.jp/watch/sm9"
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", side_effect=err):
            r = self.post_url(url)
        self.assertEqual((r.status_code, r.json["reason"], r.json["auth_profile"]),
                         (401, "profile_unknown", "niconico"))
        self.assertIn("profile=niconico", r.json["login_url"])
        # 有効な cookie を自動で使ってログイン要求 → 失効として記録
        (Path(self.dir) / "niconico.txt").write_bytes(b"x")
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", side_effect=err):
            r = self.post_url(url)
        self.assertEqual((r.json["reason"], r.json["auth_profile"]), ("cookie_expired", "niconico"))
        self.assertEqual(self.c.profile_state(self.redis, "niconico"), "expired")
        # 失効中: cookie なしで解析し、ログイン要求なら失効として案内
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", side_effect=err) as probe:
            r = self.post_url(url)
        self.assertEqual((probe.call_args.args[4], r.json["reason"]), (None, "cookie_expired"))
        # 対応するプロファイルが無いサイト
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", side_effect=err):
            r = self.post_url("https://vimeo.com/1")
        self.assertEqual((r.json["reason"], r.json["auth_profile"]), ("cookie_missing", None))

    def test_unknown_profile(self) -> None:
        with mock.patch.object(self.m.probe, "probe_and_build_jobs") as probe:
            r = self.post(auth_profile="ghost")
        self.assertEqual((r.status_code, r.json["reason"]), (401, "profile_unknown"))
        probe.assert_not_called()

    def test_other_probe_failure_requests_update_check_without_restart(self) -> None:
        with mock.patch.object(self.m.probe, "probe_and_build_jobs",
                               side_effect=RuntimeError("boom")), \
                mock.patch("os._exit") as exit_:
            r = self.post()
        self.assertEqual(r.status_code, 400)
        # プロセスは再起動せず、dispatcher へ更新確認を依頼するだけ
        exit_.assert_not_called()
        self.assertEqual(self.redis.published, [("ytdlp:events", "check_update")])

    def test_rejects_forbidden_options_and_bad_profile(self) -> None:
        for opts in ("-u a -p b", "--cookies /etc/passwd", "--netrc-cmd id"):
            r = self.post(options=opts)
            self.assertEqual(r.status_code, 400, opts)
            self.assertIn("not allowed", r.json["message"])
        self.assertEqual(self.post(auth_profile="../x").status_code, 400)
        self.assertEqual(self.post(auth_profile=5).status_code, 400)

    def test_disallowed_options_change_nothing(self) -> None:
        for opts in ("--exec id", "--use-postprocessor Exec:exec_cmd=id",
                     "--config-locations /x", "--plugin-dirs /x", "--ffmpeg-location /x",
                     "-o infojson:/tmp/x", "--print-to-file title /tmp/x",
                     "--download-archive /tmp/x", "--brand-new-option"):
            with mock.patch("subprocess.run") as run:
                for path in ("/download", "/schedule"):
                    r = self.client.post(path, json={"url": "https://x/1", "options": opts})
                    self.assertEqual(r.status_code, 400, (path, opts))
                run.assert_not_called()
        self.assertEqual((self.redis.lists, self.redis.published), ({}, []))

    def test_rejected_value_is_not_shown_or_logged(self) -> None:
        for opts, name in (("--password=TOPSECRET", "--password"), ("-pTOPSECRET", "-p"),
                           ("-p TOPSECRET", "-p")):
            with mock.patch("builtins.print") as out:
                r = self.post(options=opts)
            self.assertEqual(r.status_code, 400)
            self.assertIn(name, r.json["message"])
            self.assertIn("auth_profile", r.json["message"])
            self.assertNotIn("TOPSECRET", r.json["message"] + str(out.call_args_list))

    def test_stored_request_with_disallowed_options_is_not_probed(self) -> None:
        self.redis.lpop = lambda k: self.redis.lists[k].pop(0) if self.redis.lists.get(k) else None
        self.redis.rpush("ytdlp:requests", json.dumps(
            {"url": "https://x/old", "options": ["--config-locations", "/x"]}))
        with mock.patch("subprocess.run") as run:
            r = self.client.post("/download/scheduled", json={})
        run.assert_not_called()
        self.assertEqual((r.status_code, r.json["count"], r.json["failed"]), (200, "0", "1"))
        self.assertEqual(len(self.redis.lists["ytdlp:requests:failed"]), 1)

    def test_url_read_as_option_is_rejected(self) -> None:
        self.redis.lpop = lambda k: self.redis.lists[k].pop(0) if self.redis.lists.get(k) else None
        with mock.patch("subprocess.run") as run:
            for url in ("--config-locations=/x", "--version", "-U"):
                for path in ("/download", "/schedule"):
                    r = self.client.post(path, json={"url": url})
                    self.assertEqual(r.status_code, 400, (path, url))
                    self.assertIn("must not start with", r.json["message"])
            self.assertEqual((self.redis.lists, self.redis.published), ({}, []))
            self.redis.rpush("ytdlp:requests", json.dumps({"url": "--version", "options": []}))
            r = self.client.post("/download/scheduled", json={})
        run.assert_not_called()
        self.assertEqual((r.json["count"], r.json["failed"]), ("0", "1"))
        self.assertEqual(len(self.redis.lists["ytdlp:requests:failed"]), 1)

    def test_probe_selects_one_video_unless_overridden(self) -> None:
        """--no-playlist を自動で付け、利用者の指定は後に、値の区切りを保って渡す。"""
        done = mock.Mock(stdout="{}")
        for options in ([], ["--yes-playlist"], ["-f", "--no-playlist", "--proxy", "--exec=id"]):
            with self.subTest(options=options), mock.patch("subprocess.run", return_value=done) as run:
                self.m.probe.probe_and_build_jobs("u", options, None, None)
                cmd = run.call_args.args[0]
                i = cmd.index("--no-playlist") + 1
                self.assertEqual(cmd[i:i + len(options)], options)

    def test_download_notifies_dispatcher(self) -> None:
        job = {"id": "a", "url": "https://x/1", "options": []}
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", return_value=[job]):
            r = self.post()
        self.assertEqual(r.status_code, 200)
        self.assertIn(("ytdlp:events", "queued"), self.redis.published)

    def test_notify_failure_does_not_fail_request(self) -> None:
        job = {"id": "a", "url": "https://x/1", "options": []}
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", return_value=[job]), \
                mock.patch.object(self.redis, "publish", side_effect=OSError("down")):
            r = self.post()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.redis.lists["ytdlp:queue"][0].count("https://x/1"), 1)

    def test_retry_resets_failed_count_and_notifies(self) -> None:
        self.redis.hset("ytdlp:jobs:failed:a", mapping={"failed_count": "3"})
        r = self.client.post("/download/retry")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json["count"], 1)
        self.assertEqual(self.redis.hgetall("ytdlp:jobs:failed:a")["failed_count"], "0")
        self.assertIn(("ytdlp:events", "queued"), self.redis.published)

    def test_retry_only_given_ids(self) -> None:
        for i in ("a-1", "b-2"):
            self.redis.hset(f"ytdlp:jobs:failed:{i}", mapping={"failed_count": "5"})
        r = self.client.post("/download/retry", json={"ids": ["a-1", "a-1", "nosuch"]})
        self.assertEqual((r.status_code, r.json["count"]), (200, 1))
        self.assertEqual(self.redis.hget("ytdlp:jobs:failed:a-1", "failed_count"), "0")
        self.assertEqual(self.redis.hget("ytdlp:jobs:failed:b-2", "failed_count"), "5")
        self.assertNotIn("ytdlp:jobs:failed:nosuch", self.redis.hashes)

    def test_retry_unknown_or_empty_ids_change_nothing(self) -> None:
        self.redis.hset("ytdlp:jobs:failed:a", mapping={"failed_count": "5"})
        for ids in (["nosuch"], ["*"], []):
            r = self.client.post("/download/retry", json={"ids": ids})
            self.assertEqual((r.status_code, r.json["count"]), (200, 0))
        self.assertEqual(self.redis.hget("ytdlp:jobs:failed:a", "failed_count"), "5")
        self.assertEqual(self.redis.published, [])

    def test_retry_rejects_invalid_body(self) -> None:
        self.redis.hset("ytdlp:jobs:failed:a", mapping={"failed_count": "5"})
        for body in ('{"ids": "a"}', '{"ids": [1]}', '{"ids": null}', '["a"]', '{"ids": ['):
            r = self.client.post("/download/retry", data=body)
            self.assertEqual(r.status_code, 400, body)
        self.assertEqual(self.redis.hget("ytdlp:jobs:failed:a", "failed_count"), "5")

    def test_savedir_must_not_be_dot_segments(self) -> None:
        with mock.patch.object(
                self.m.probe, "probe_and_build_jobs", return_value=[]) as probe:
            for path in ("/download", "/schedule"):
                for bad in ("..", " .. ", ".", "\u3000.."):
                    r = self.client.post(path, json={"url": "https://x/1", "savedir": bad})
                    self.assertEqual(r.status_code, 400, (path, bad))
            probe.assert_not_called()
            self.assertEqual(self.redis.lists, {})
            self.assertEqual(self.post(savedir="a..b").status_code, 200)
            self.assertEqual(probe.call_args.args[2], "a..b")
            self.assertEqual(self.post(savedir="../b").status_code, 200)
            self.assertEqual(probe.call_args.args[2], ".._b")

    def test_retry_does_not_resurrect_key_taken_by_worker(self) -> None:
        # scan で見つけた直後に、worker が in_progress へ RENAME した状況を模す
        self.redis.hset("ytdlp:jobs:failed:b", mapping={"failed_count": "2"})
        real_hset = self.redis.hset

        def racing_hset(key: str, *a: object, **kw: object) -> int:
            if key == "ytdlp:jobs:failed:b":
                self.redis.hashes.pop(key, None)
            return real_hset(key, *a, **kw)

        with mock.patch.object(self.redis, "hset", side_effect=racing_hset):
            r = self.client.post("/download/retry")
        self.assertEqual(r.json["count"], 0)
        self.assertNotIn("ytdlp:jobs:failed:b", self.redis.hashes)

    def test_profile_passed_to_job_and_queue(self) -> None:
        job = {"id": "a", "url": "https://x/1", "options": [], "auth_profile": "nico"}
        with mock.patch.object(self.m.probe, "probe_and_build_jobs", return_value=[job]):
            r = self.post(auth_profile="nico")
        self.assertEqual(r.status_code, 200)
        queued = json.loads(self.redis.lists["ytdlp:queue"][0])
        self.assertEqual(queued["auth_profile"], "nico")

    def test_schedule_keeps_profile_and_requeues_on_login_required(self) -> None:
        self.client.post("/schedule", json={"url": "https://x/1", "auth_profile": "nico"})
        self.assertEqual(json.loads(self.redis.lists["ytdlp:requests"][0])["auth_profile"], "nico")
        self.redis.lpop = lambda k: self.redis.lists[k].pop(0) if self.redis.lists.get(k) else None
        self.c.mark_expired(self.redis, "nico")
        r = self.client.post("/download/scheduled", json={})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(len(self.redis.lists["ytdlp:requests"]), 1, "予約が失われない")

    def test_failed_scheduled_request_is_moved_aside_and_rest_continues(self) -> None:
        self.redis.lpop = lambda k: self.redis.lists[k].pop(0) if self.redis.lists.get(k) else None
        for url in ("https://x/bad", "https://x/ok"):
            self.client.post("/schedule", json={"url": url})
        job = {"id": "a", "url": "https://x/ok", "options": []}

        def probe(url: str, *_a: object, **_kw: object) -> list[dict]:
            if url.endswith("bad"):
                raise RuntimeError("boom")
            return [job]

        with mock.patch.object(self.m.probe, "probe_and_build_jobs", side_effect=probe):
            r = self.client.post("/download/scheduled", json={})
        self.assertEqual((r.status_code, r.json["count"], r.json["failed"]), (200, "1", "1"))
        failed = self.redis.lists["ytdlp:requests:failed"]
        self.assertEqual([json.loads(x)["url"] for x in failed], ["https://x/bad"])
        self.assertEqual(self.redis.lists.get("ytdlp:requests", []), [])
        self.assertEqual(len(self.redis.lists["ytdlp:queue"]), 1)

    def test_same_url_twice_gets_distinct_job_ids(self) -> None:
        out = json.dumps({"id": "v1", "title": "t", "webpage_url": "https://x/v1"})
        with mock.patch("subprocess.run", return_value=mock.Mock(stdout=out + "\n")):
            first = self.m.probe.probe_and_build_jobs("https://x/1", [], None, None)
            second = self.m.probe.probe_and_build_jobs("https://x/1", [], None, None)
        self.assertNotEqual(first[0]["id"], second[0]["id"])
        self.assertTrue(first[0]["id"].startswith("v1-"))
        self.assertEqual(first[0]["filename"], second[0]["filename"])
        self.assertLessEqual(len(first[0]["id"].encode()), self.m.probe.MAX_JOB_ID_BYTES)

    def test_slash_in_title_does_not_cut_the_name(self) -> None:
        out = json.dumps({"id": "v1", "title": "題名【7/10】", "uploader": "A/B", "webpage_url": "https://x/v1"})
        with mock.patch("subprocess.run", return_value=mock.Mock(stdout=out + "\n")):
            plain = self.m.probe.probe_and_build_jobs("https://x/1", [], None, None)
            named = self.m.probe.probe_and_build_jobs("https://x/1", [], None, "%(uploader)s-%(title)s")
        self.assertEqual(plain[0]["filename"], "題名【7_10】")
        self.assertEqual(named[0]["filename"], "A_B-題名【7_10】")

    def test_missing_title_is_replaced_by_id(self) -> None:
        out = json.dumps({"id": "v1", "url": "https://x/v1"})
        with mock.patch("subprocess.run", return_value=mock.Mock(stdout=out + "\n")):
            jobs = self.m.probe.probe_and_build_jobs("https://x/1", [], None, "%(title)s [%(id)s]")
        self.assertEqual(jobs[0]["filename"], "v1 [v1]")

    def test_profiles_endpoint_hides_content(self) -> None:
        r = self.client.get("/auth/profiles")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json[0]["profile"], "nico")
        self.assertNotIn("TOPSECRETVALUE", r.get_data(as_text=True))

    def test_probe_uses_temp_cookie_copy_and_writes_back(self) -> None:
        out = json.dumps({"id": "v1", "title": "t", "webpage_url": "https://x/v1"})
        seen = {}

        def fake_run(cmd, **_kw):  # noqa: ANN001, ANN202
            path = cmd[cmd.index("--cookies") + 1]
            seen["path"] = path
            Path(path).write_bytes(b"# Netscape\nREFRESHED\n")  # yt-dlp の更新を模擬
            return mock.Mock(stdout=out + "\n")

        with mock.patch("subprocess.run", side_effect=fake_run):
            jobs = self.m.probe.probe_and_build_jobs(
                "https://x/1", [], None, None, "nico")
        self.assertEqual(jobs[0]["auth_profile"], "nico")
        self.assertNotEqual(seen["path"], str(Path(self.dir) / "nico.txt"))
        self.assertIn(b"REFRESHED", (Path(self.dir) / "nico.txt").read_bytes())

    def test_probe_login_required_error(self) -> None:
        import subprocess
        e = subprocess.CalledProcessError(
            1, ["yt-dlp"], stderr="ERROR: Sensitive content, login required. Use --cookies, ...")
        with mock.patch("subprocess.run", side_effect=e), \
                self.assertRaises(self.c.LoginRequiredError):
            self.m.probe.probe_and_build_jobs("https://x/1", [], None, None, None)


class StartTest(unittest.TestCase):
    """main.py (Redis への接続と待ち受けの開始) の単体テスト。"""

    def setUp(self) -> None:
        self.main = load_service("api", tempfile.mkdtemp(), entry=True)

    def test_marks_interrupted_requests_before_serving(self) -> None:
        client = FakeRedis()
        with mock.patch("redis.Redis.from_url", return_value=client), \
                mock.patch.object(self.main.intakes, "recover", return_value=1) as recover, \
                mock.patch.object(self.main.api_app.THUMBNAILS, "prune_forever"), \
                mock.patch.object(self.main, "serve") as serve:
            serve.side_effect = lambda *_a, **_kw: recover.assert_called_once_with(client)
            self.main.main()
        serve.assert_called_once_with(self.main.api_app.app, host="0.0.0.0", port=5000)
        self.assertIs(self.main.api_app.redis_client, client)

    def test_redis_down(self) -> None:
        with mock.patch("redis.Redis.from_url", side_effect=OSError("down")), \
                mock.patch.object(self.main, "serve") as serve:
            with mock.patch.object(self.main.api_app, "DEBUG_MODE", False), \
                    self.assertRaises(SystemExit) as stopped:
                self.main.main()
            self.assertEqual(stopped.exception.code, 1)
            serve.assert_not_called()
            with mock.patch.object(self.main.api_app, "DEBUG_MODE", True):
                self.main.main()
            serve.assert_called_once()


if __name__ == "__main__":
    unittest.main()
