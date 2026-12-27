"""ワーカーの停止・リースの失効・出力先の単体テスト。"""
from __future__ import annotations

import json
import os
import signal
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import FakeRedis, load_service


class RuntimeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.mkdtemp()
        self.download = tempfile.mkdtemp()
        os.environ["DOWNLOAD_DIR"] = self.download
        self.redis = FakeRedis()
        self.m = load_service("worker", self.dir, self.redis)
        self.download_module = __import__("download")

    def test_stop_request_terminates_ytdlp_and_kills_after_grace(self) -> None:
        stop = threading.Event()
        proc = mock.Mock()
        proc.poll.return_value = None
        proc.wait.side_effect = [__import__("subprocess").TimeoutExpired("yt-dlp", 1), None]
        release = threading.Event()

        def fake_run(job: dict, on_process_start: object = None) -> tuple[bool, str]:
            on_process_start(proc)
            release.wait(5)
            return False, "killed"

        def set_stop() -> None:
            time.sleep(0.5)
            stop.set()
            release.set()

        threading.Thread(target=set_stop, daemon=True).start()
        with mock.patch.object(self.m, "run_yt_dlp", side_effect=fake_run):
            status, _ = self.m._execute({"id": "j"}, stop)
        self.assertEqual(status, "interrupted")
        proc.send_signal.assert_called_once_with(signal.SIGTERM)
        proc.kill.assert_called_once()

    def test_heartbeat_failure_for_lease_ttl_stops_the_job(self) -> None:
        stop, finished = threading.Event(), threading.Event()
        with mock.patch.object(self.m, "LEASE_TTL", 0), \
                mock.patch.object(self.m, "HEARTBEAT_INTERVAL", 0.01), \
                mock.patch.object(self.m.jobs, "renew_lease", side_effect=OSError("redis down")):
            t = threading.Thread(target=self.m._heartbeat_loop, args=("w1", finished, stop))
            t.start()
            self.assertTrue(stop.wait(2))
            finished.set()
            t.join(2)

    def test_output_template_uses_savedir_filename_or_job_id(self) -> None:
        seen: list[list[str]] = []

        class Proc:
            returncode = 0

            def __init__(self, cmd: list[str], **kw: object) -> None:
                seen.append(cmd)

            def communicate(self) -> tuple[str, str]:
                return "ok", ""

        with mock.patch("subprocess.Popen", Proc):
            self.download_module.run_yt_dlp({"id": "j1", "url": "u", "savedir": "dir", "filename": "a/b:c"})
            self.download_module.run_yt_dlp({"id": "j2", "url": "u", "savedir": "", "filename": ""})
            self.download_module.run_yt_dlp({"id": "j1", "url": "u", "savedir": "dir", "filename": "a/b:c"})
        outs = [c[c.index("-o") + 1] for c in seen]
        self.assertEqual(outs[0], str(Path(self.download) / "dir" / "a_b_c.%(ext)s"))
        self.assertEqual(outs[1], str(Path(self.download) / "j2.%(ext)s"))
        self.assertEqual(outs[0], outs[2], "再実行でも同じ出力先を使う")
        self.assertNotIn("--no-continue", seen[0])
        self.assertTrue((Path(self.download) / "dir").is_dir())

        with mock.patch("subprocess.Popen", Proc):
            self.download_module.run_yt_dlp({"id": "j3", "url": "u", "savedir": "5%", "filename": "50%(title)s 100%"})
        self.assertEqual(
            seen[-1][seen[-1].index("-o") + 1],
            str(Path(self.download) / "5%%" / "50%%(title)s 100%%.%(ext)s"), "% を書式として読ませない")

    def test_file_name_keeps_whole_title(self) -> None:
        def name(title: str) -> str:
            return self.download_module.output_target({"id": "j", "filename": title})[1]

        self.assertEqual(name("題名【7/10】"), "題名【7_10】", "/ より前を捨てない")
        self.assertEqual(name("../../etc/x"), ".._.._etc_x")
        long = name("a" + "あ" * 100)
        self.assertEqual(long, "a" + "あ" * 66, "文字の途中で切らない")
        # 連番と、yt-dlp の途中のファイルの印を付けても作れる
        (Path(self.download) / f"{long} (12).f251-drc.webm.part-Frag1234.part").touch()

    def test_destination_outside_download_dir_is_rejected(self) -> None:
        root = Path(self.download) / "root"
        self.download_module.SAVEDIR = root
        outside = str(Path(self.download) / "outside")
        for i, savedir in enumerate(("..", "../outside", "a/../../outside", outside)):
            self.redis.rpush("ytdlp:queue", json.dumps(
                {"id": f"o{i}", "url": "u", "options": [], "savedir": savedir, "filename": "f"}))
            with mock.patch.object(self.m, "run_yt_dlp") as run, \
                    mock.patch.object(self.m.jobs, "take_retryable_failed", return_value=None):
                self.assertEqual(self.m.run_once("w1", threading.Event()), 0)
            run.assert_not_called()
            record = self.redis.hgetall(f"ytdlp:jobs:failed:o{i}")
            self.assertIn("invalid savedir", record["error"])
            self.assertEqual(record["failed_count"], "1")
        self.assertEqual(list(Path(self.download).iterdir()), [], "ディレクトリを作らない")

    def test_unavailable_destination_is_recorded_and_retried(self) -> None:
        """保存先につながらなければ理由付きの失敗にし、つながった後の再試行で保存する。"""
        blocked = Path(self.download) / "nas"
        blocked.write_text("")   # フォルダを作れない状態
        self.download_module.SAVEDIR = blocked
        self.redis.rpush("ytdlp:queue", json.dumps(
            {"id": "n", "url": "u", "options": [], "savedir": "d", "filename": "f"}))
        self.assertEqual(self.m.run("w1", threading.Event()), 0)
        failed = self.redis.hgetall("ytdlp:jobs:failed:n")
        self.assertIn("保存先のフォルダを使えません", failed["error"])
        self.assertEqual((failed["failed_count"], failed["error_code"]), ("1", ""))

        # 保存名が決まった後の再試行で、また切れていた場合
        self.redis.hset("ytdlp:jobs:failed:n", mapping={"output_name": "f"})
        self.assertEqual(self.m.run("w1", threading.Event()), 0)
        self.assertEqual(self.redis.hgetall("ytdlp:jobs:failed:n")["failed_count"], "2")

        blocked.unlink()
        with mock.patch("subprocess.Popen") as popen:
            popen.return_value.communicate.return_value = ("ok", "")
            popen.return_value.returncode = 0
            self.assertEqual(self.m.run("w1", threading.Event()), 0)
        self.assertIn("ytdlp:jobs:completed:n", self.redis.hashes)
        self.assertTrue((blocked / "d").is_dir())

    def test_job_with_disallowed_options_is_not_executed(self) -> None:
        with mock.patch("subprocess.Popen") as popen:
            self.redis.rpush("ytdlp:queue", json.dumps(
                {"id": "q", "url": "u", "options": ["--exec", "id"], "savedir": "d", "filename": "f"}))
            self.assertEqual(self.m.run_once("w1", threading.Event()), 0)
            queued = self.redis.hgetall("ytdlp:jobs:failed:q")
            self.redis.delete("ytdlp:jobs:failed:q")
            # 失敗ジョブの再試行 (保存名が決まっているもの) でも検査する
            self.redis.hset("ytdlp:jobs:failed:r", mapping={
                "failed_count": "1", "url": "u", "options": '["--password", "TOPSECRET"]',
                "savedir": "", "filename": "f", "output_name": "f"})
            self.assertEqual(self.m.run_once("w1", threading.Event()), 0)
        popen.assert_not_called()
        self.assertIn("--exec is not allowed", queued["error"])
        self.assertEqual((queued["failed_count"], queued["error_code"]), ("1", ""))
        retried = self.redis.hgetall("ytdlp:jobs:failed:r")
        self.assertIn("--password is not allowed", retried["error"])
        self.assertNotIn("TOPSECRET", retried["error"])
        self.assertEqual((retried["failed_count"], retried["error_code"]), ("2", ""))
        self.assertEqual(list(Path(self.download).iterdir()), [], "ディレクトリを作らない")

    def test_module_is_applied_to_queued_and_retried_jobs(self) -> None:
        url = "https://www.bilibili.com/ja/video/BV1/"
        module = {"version": 1, "steps": [{"hosts": ["www.bilibili.com"], "path": "/ja/{rest+}", "set_path": "/my/{rest}"}]}
        job = {"url": url, "options": ["--add-headers", "User-Agent:mine"], "savedir": "", "filename": "f"}

        def run() -> list[str]:
            proc = mock.Mock(returncode=1, **{"communicate.return_value": ("", "boom"), "poll.return_value": 1})
            with mock.patch("subprocess.Popen", return_value=proc) as popen:
                self.assertEqual(self.m.run_once("w1", threading.Event()), 0)
            return popen.call_args.args[0]

        # 前の版の記録 (module が無い) には、標準のモジュールを使う
        self.redis.hset("ytdlp:jobs:failed:old", mapping={
            **job, "options": json.dumps(job["options"]), "failed_count": "4", "output_name": "f"})
        cmd = run()
        self.assertEqual(cmd[-1], "https://www.bilibili.com/video/BV1/")
        self.assertLess(cmd.index("User-Agent:yt-dlp"), cmd.index("User-Agent:mine"))
        self.assertEqual(self.redis.hgetall("ytdlp:jobs:failed:old")["url"], url, "記録は送られた URL のまま")
        self.redis.rpush("ytdlp:queue", json.dumps({**job, "id": "new", "module": module}))
        for _ in ("最初", "再試行"):
            cmd = run()
            self.assertEqual(cmd[-1], "https://www.bilibili.com/my/video/BV1/")
            self.assertNotIn("User-Agent:yt-dlp", cmd)

    def test_options_for_the_sent_url_are_kept_after_probe(self) -> None:
        """解析で URL が変わり、処理の対象から外れても、保存でオプションが付く。"""
        step = {"hosts": ["www.bilibili.com"], "path": "/{lang}/video/{rest+}", "options": ["-f", "wa"]}
        self.redis.rpush("ytdlp:queue", json.dumps({
            "id": "j", "url": "https://www.bilibili.com/video/BV1/", "module_url": "https://www.bilibili.com/ja/video/BV1/",
            "options": [], "savedir": "", "filename": "f", "module": {"version": 1, "steps": [step]}}))
        for _ in ("最初", "再試行"):
            proc = mock.Mock(returncode=1, **{"communicate.return_value": ("", "boom"), "poll.return_value": 1})
            with mock.patch("subprocess.Popen", return_value=proc) as popen:
                self.m.run_once("w1", threading.Event())
            cmd = popen.call_args.args[0]
            self.assertEqual((cmd[-1], cmd.count("wa")), ("https://www.bilibili.com/video/BV1/", 1))

    def test_job_with_disallowed_module_is_not_executed(self) -> None:
        module = {"version": 1, "steps": [{"hosts": ["a"], "path": "/", "options": ["--exec", "id"]}]}
        self.redis.rpush("ytdlp:queue", json.dumps({"id": "q", "url": "u", "options": [], "module": module}))
        with mock.patch("subprocess.Popen") as popen:
            self.assertEqual(self.m.run_once("w1", threading.Event()), 0)
        popen.assert_not_called()
        self.assertIn("--exec is not allowed", self.redis.hgetall("ytdlp:jobs:failed:q")["error"])

    def test_job_with_url_read_as_option_is_not_executed(self) -> None:
        self.redis.rpush("ytdlp:queue", json.dumps(
            {"id": "q", "url": "--version", "options": [], "savedir": "d", "filename": "f"}))
        with mock.patch("subprocess.Popen") as popen:
            self.assertEqual(self.m.run_once("w1", threading.Event()), 0)
        popen.assert_not_called()
        record = self.redis.hgetall("ytdlp:jobs:failed:q")
        self.assertIn("must not start with", record["error"])
        self.assertEqual((record["failed_count"], record["error_code"]), ("1", ""))

    def test_symlink_under_download_dir_is_allowed(self) -> None:
        root = Path(self.download) / "root"
        (Path(self.download) / "nas").mkdir()
        root.mkdir()
        (root / "link").symlink_to(Path(self.download) / "nas")
        self.download_module.SAVEDIR = root
        self.assertEqual(
            self.download_module.output_target({"id": "j", "savedir": "link", "filename": "f"}),
            (root / "link", "f"))

    def test_failed_job_is_retried_with_same_destination(self) -> None:
        self.redis.hset("ytdlp:jobs:failed:r1", mapping={
            "failed_count": "1", "url": "u", "options": "[]", "savedir": "dir", "filename": "f"})
        jobs_seen: list[dict] = []

        def fake_run(job: dict, on_process_start: object = None) -> tuple[bool, str]:
            jobs_seen.append(job)
            return True, "ok"

        with mock.patch.object(self.m, "run_yt_dlp", side_effect=fake_run):
            self.m.run_once("w1", threading.Event())
        self.assertEqual((jobs_seen[0]["savedir"], jobs_seen[0]["filename"]), ("dir", "f"))

    def test_youtube_defaults_added_and_explicit_choice_kept(self) -> None:
        added = sys.modules["ytdlp_options"].with_youtube_defaults(["-f", "b"])
        self.assertEqual(added[-2:], ["--extractor-args", "youtube:player_client=default,mweb"])
        explicit = ["--extractor-args", "youtube:player_client=ios"]
        self.assertEqual(sys.modules["ytdlp_options"].with_youtube_defaults(explicit), explicit)
        merged = sys.modules["ytdlp_options"].with_youtube_defaults(["--extractor-args", "youtube:lang=ja"])
        self.assertEqual(merged, ["--extractor-args", "youtube:lang=ja;player_client=default,mweb"])

    def reserve(self, base: str, job_id: str) -> str:
        return self.m.jobs.reserve_output_name(self.redis, Path(self.download), base, job_id, 100)

    def test_output_name_gets_numbers_when_destination_has_same_name(self) -> None:
        self.assertEqual(self.reserve("t", "j0"), "t")
        (Path(self.download) / "u.mp4").write_text("x")
        self.assertEqual(self.reserve("u", "j1"), "u_001")
        (Path(self.download) / "u_001.mp4.part").write_text("x")
        self.assertEqual(self.reserve("u", "j2"), "u_002")

    def test_output_name_treats_other_extensions_and_partial_files_as_same_name(self) -> None:
        (Path(self.download) / "v.f137.mp4.part").write_text("x")
        self.assertEqual(self.reserve("v", "j1"), "v_001")
        (Path(self.download) / "w_001.mp4").write_text("x")
        self.assertEqual(self.reserve("w", "j2"), "w", "連番つきの別名は w の競合にならない")

    def test_output_name_is_recorded_stable_and_not_shared_between_jobs(self) -> None:
        self.assertEqual(self.reserve("x", "ja"), "x")
        self.assertEqual(self.reserve("x", "ja"), "x", "同じジョブなら同じ名前")
        self.assertEqual(self.reserve("x", "jb"), "x_001", "同時に走る別のジョブとは重ならない")
        self.redis.rpush("ytdlp:queue", json.dumps({"id": "jc", "url": "u", "options": [], "filename": "y"}))
        (Path(self.download) / "y.mp4").write_text("old")
        jobs_seen: list[dict] = []

        def fake_run(job: dict, on_process_start: object = None) -> tuple[bool, str]:
            jobs_seen.append(dict(job))
            return False, "boom"

        with mock.patch.object(self.m, "run_yt_dlp", side_effect=fake_run):
            self.m.run_once("w1", threading.Event())
        failed = self.redis.hgetall("ytdlp:jobs:failed:jc")
        self.assertEqual((jobs_seen[0]["output_name"], failed["output_name"]), ("y_001", "y_001"))
        with mock.patch.object(self.m, "run_yt_dlp", side_effect=fake_run):
            self.m.run_once("w1", threading.Event())
        self.assertEqual(jobs_seen[1]["output_name"], "y_001", "再実行では記録された名前を使う")

    def test_output_name_numbers_grow_past_three_digits(self) -> None:
        for name in ("z", *(f"z_{n:03d}" for n in range(1, 1000))):
            (Path(self.download) / f"{name}.mp4").write_text("x")
        self.assertEqual(self.reserve("z", "j1"), "z_1000")

    # ---- 再実行 (完了のやり直し) ------------------------------------------------

    def rerun(self, result: object, **job: object) -> None:
        """再実行のジョブを 1 件動かす。result(出力先の拡張子を除いたパス) が yt-dlp の代わりをする。"""
        if job:
            self.redis.rpush("ytdlp:queue", json.dumps({
                "id": "r", "url": "u", "options": [], "savedir": "", "filename": "f", "output_name": "f",
                "overwrite": True, **job}))

        def fake(job: dict, url: str, options: list, target: Path, on_start: object = None) -> tuple[bool, str]:
            return result(target)

        with mock.patch.object(self.download_module, "_download", side_effect=fake):
            self.m.run_once("w1", threading.Event())

    def saved(self) -> dict[str, str]:
        return {str(p.relative_to(self.download)): p.read_text()
                for p in Path(self.download).rglob("*") if p.is_file()}

    def status(self) -> str:
        return next(k for k in self.redis.hashes if k.endswith(":r")).split(":")[2]

    def fetch(self, target: Path) -> tuple[bool, str]:
        Path(f"{target}.mp4").write_text("new")
        Path(f"{target}.ja.vtt").write_text("sub")
        return True, "ok"

    def break_off(self, target: Path) -> tuple[bool, str]:
        Path(f"{target}.mp4.part").write_text("half")
        return False, "ERROR: boom"

    def test_rerun_replaces_the_file_after_success(self) -> None:
        (Path(self.download) / "f.mp4").write_text("old")
        seen: list[dict] = []

        def fetch(target: Path) -> tuple[bool, str]:
            seen.append(self.saved())
            return self.fetch(target)

        self.rerun(fetch, output_name="f")
        self.assertEqual(seen, [{"f.mp4": "old"}], "取得の間は前のファイルのまま")
        self.assertEqual(self.saved(), {"f.mp4": "new", "f.ja.vtt": "sub"})
        self.assertEqual((self.status(), list(Path(self.download).iterdir()).__len__()), ("completed", 2))

    def test_failed_rerun_keeps_the_file_and_retry_replaces_it(self) -> None:
        (Path(self.download) / "f.mp4").write_text("old")
        self.rerun(self.break_off, output_name="f")
        self.assertEqual((self.status(), self.saved()), ("failed", {"f.mp4": "old"}))
        self.assertEqual([p.name for p in Path(self.download).iterdir()], ["f.mp4"], "一時フォルダを残さない")
        self.rerun(self.fetch)   # 自動の再試行
        self.assertEqual((self.status(), self.saved()), ("completed", {"f.mp4": "new", "f.ja.vtt": "sub"}))

    def test_interrupted_rerun_is_cleaned_and_fetched_from_the_start(self) -> None:
        (Path(self.download) / "f.mp4").write_text("old")
        work = self.download_module.rerun_dir(Path(self.download), "r")
        work.mkdir()
        (work / "f.mp4.part").write_text("left by a crash")
        seen: list[list[str]] = []

        def fetch(target: Path) -> tuple[bool, str]:
            seen.append([p.name for p in target.parent.iterdir()])
            return self.fetch(target)

        self.rerun(fetch, output_name="f")
        self.assertEqual(seen, [[]])
        self.assertEqual(self.saved(), {"f.mp4": "new", "f.ja.vtt": "sub"})
        self.assertFalse(work.exists())

    def test_rerun_without_previous_file_uses_the_same_name(self) -> None:
        self.rerun(self.fetch, output_name="f_001")
        self.assertEqual(sorted(self.saved()), ["f_001.ja.vtt", "f_001.mp4"])
        self.assertEqual(self.reserve("f_001", "other"), "f_001_001", "別のジョブは同じ名前を使わない")

    def test_rerun_of_record_without_output_name_does_not_add_number(self) -> None:
        (Path(self.download) / "f.mp4").write_text("old")
        self.rerun(self.fetch, output_name="")
        self.assertEqual(self.saved()["f.mp4"], "new")

    def test_rerun_reports_file_that_cannot_be_replaced(self) -> None:
        (Path(self.download) / "f.mp4").write_text("old")

        def fetch(target: Path) -> tuple[bool, str]:
            Path(f"{target}.mp4").write_text("new content")   # 大きいので先に移される
            Path(f"{target}.ja.vtt").write_text("sub")
            return True, "ok"

        with mock.patch.object(self.download_module.files, "replace", side_effect=PermissionError("in use")):
            self.rerun(fetch, output_name="f")
        self.assertEqual(self.saved(), {"f.mp4": "old"})
        self.assertIn("ファイルを使っているアプリを閉じて", self.redis.hget("ytdlp:jobs:failed:r", "error"))

    def test_rerun_with_long_name(self) -> None:
        name = "a" * 200
        self.rerun(self.fetch, filename=name, output_name=name)
        self.assertEqual(sorted(self.saved()), [f"{name}.ja.vtt", f"{name}.mp4"])

    def test_worker_id_comes_from_environment(self) -> None:
        main = load_service("worker", self.dir, entry=True)
        with mock.patch.dict(os.environ, {"WORKER_ID": "w-fixed"}), \
                mock.patch("redis.Redis.from_url", return_value=self.redis), \
                mock.patch.object(main.worker_run.jobs, "acquire_lease") as acquire, \
                mock.patch.object(main.worker_run, "run_once", return_value=0), \
                mock.patch.object(main.signal, "signal"):
            self.assertEqual(main.main(), 0)
        self.assertEqual(acquire.call_args.args, (self.redis, "w-fixed", 60))

    def test_exit_code_when_redis_is_down(self) -> None:
        main = load_service("worker", self.dir, entry=True)
        with mock.patch("redis.Redis.from_url", side_effect=OSError("down")), \
                mock.patch.object(main.worker_run, "run") as run:
            self.assertEqual(main.main(), 1)
        run.assert_not_called()

    def test_default_settings(self) -> None:
        self.assertEqual((self.m.STOP_GRACE, self.m.HEARTBEAT_INTERVAL, self.m.LEASE_TTL), (20, 10, 60))

    def test_failure_record_never_contains_cookie_values(self) -> None:
        self.redis.hset("ytdlp:jobs:in_progress:s", mapping={"failed_count": "0"})
        cookie = Path(self.dir) / "nico.txt"
        cookie.write_text("# Netscape\nTOPSECRETVALUE\n")
        job = {"id": "s", "url": "https://www.nicovideo.jp/x", "auth_profile": "nico"}
        # yt-dlp の出力に cookie の値は含まれない。ジョブの記録にも値は入らない。
        self.m.record_failure("ytdlp:jobs:in_progress:s", job["auth_profile"], "login required", job["url"])
        self.assertNotIn("TOPSECRETVALUE", json.dumps(self.redis.hashes))


if __name__ == "__main__":
    unittest.main()
