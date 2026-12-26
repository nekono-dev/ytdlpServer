"""Docker 版の自動更新 (services/updater)。Git は一時フォルダの本物を、docker は偽物を使う。

本物のコンテナでの動作は self-update-smoke.sh で確かめる。
"""
from __future__ import annotations

import contextlib
import io
import itertools
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

if os.name == "nt":
    msg = "Docker 版だけの機能"
    raise unittest.SkipTest(msg)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "services" / "updater" / "src"))
import self_update_apply as apply
import self_update_docker as sdocker
import self_update_github as github
import self_update_repo as srepo
import self_update_stack as stack
import self_update_watch as watch
from self_update_state import State

DockerError, RepoError = sdocker.DockerError, srepo.RepoError
COMPOSE = "a: 1\nb: 1\nc: 1\nd: 1\nsave: /mnt\nf: 1\ng: 1\nh: 1\nport: 80\n"


class GitCase(unittest.TestCase):
    """origin (配布元) と、それを clone した作業フォルダ work を作る。"""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.origin, self.work = Path(tmp.name, "origin"), Path(tmp.name, "work")
        self.origin.mkdir()
        self.git(self.origin, "init", "-q", "-b", "main")
        self.old = self.commit({"compose.yml": COMPOSE, "app.py": "1\n"})
        self.git(self.origin.parent, "clone", "-q", str(self.origin), str(self.work))
        self.repo = srepo.Repo(self.work)

    def git(self, cwd: Path, *args: str) -> str:
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                              cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files: dict[str, str], cwd: Path | None = None) -> str:
        cwd = cwd or self.origin
        for name, text in files.items():
            (cwd / name).write_text(text)
        self.git(cwd, "add", "-A")
        self.git(cwd, "commit", "-qm", "c")
        return self.git(cwd, "rev-parse", "HEAD")

    def read(self, name: str = "compose.yml") -> str:
        return (self.work / name).read_text()

    def edit(self, old: str = "save: /mnt", new: str = "save: /video") -> None:
        (self.work / "compose.yml").write_text(self.read().replace(old, new))

    def take(self, target: str) -> str:
        self.repo.fetch(str(self.origin))
        local = self.repo.check(target)
        self.repo.advance(target, local)
        return local


class RepoTest(GitCase):
    def test_keeps_local_changes(self) -> None:
        self.edit()
        self.git(self.work, "stash", "push", "-m", "mine")
        self.edit()
        new = self.commit({"compose.yml": COMPOSE.replace("port: 80", "port: 81")})
        self.take(new)
        self.assertEqual(self.repo.head(), new)
        self.assertIn("save: /video", self.read())
        self.assertIn("port: 81", self.read())
        self.assertEqual(len(self.git(self.work, "stash", "list").splitlines()), 1)

    def assert_refused(self, target: str, reason: str) -> None:
        before = self.repo.head(), self.read(), self.git(self.work, "status", "--porcelain")
        with self.assertRaisesRegex(RepoError, reason):
            self.take(target)
        self.assertEqual(before, (self.repo.head(), self.read(), self.git(self.work, "status", "--porcelain")))

    def test_conflict(self) -> None:
        self.edit()
        self.assert_refused(self.commit({"compose.yml": COMPOSE.replace("/mnt", "/other")}), "compose.yml")

    def test_other_branch(self) -> None:
        new = self.commit({"app.py": "2\n"})
        self.git(self.work, "checkout", "-qb", "mine")
        self.assert_refused(new, "main ブランチではありません: mine")

    def test_local_commit(self) -> None:
        new = self.commit({"app.py": "2\n"})
        self.commit({"mine.py": "1\n"}, self.work)
        self.assert_refused(new, "main に無いコミット")

    def test_untracked_file_in_the_way(self) -> None:
        self.edit()
        (self.work / "new.py").write_text("mine\n")
        self.assert_refused(self.commit({"new.py": "theirs\n"}), "new.py")
        self.assertEqual(self.read("new.py"), "mine\n")

    def test_restore(self) -> None:
        self.edit()
        new = self.commit({"compose.yml": COMPOSE.replace("port: 80", "port: 81"), "new.py": "1\n"})
        local = self.take(new)
        self.edit("a: 1", "a: 2")   # 更新の後に加えた変更
        self.repo.restore(self.old, local, advanced=True)
        self.assertEqual(self.repo.head(), self.old)
        self.assertEqual(self.read(), COMPOSE.replace("/mnt", "/video").replace("a: 1", "a: 2"))
        self.assertFalse((self.work / "new.py").exists())

    def test_restore_when_stopped_halfway(self) -> None:
        """手元の変更を外した後、当て直す前に止まっても失わない。"""
        self.edit()
        new = self.commit({"app.py": "2\n"})
        self.repo.fetch(str(self.origin))
        local = self.repo.check(new)
        for commit in (self.old, new):
            with self.subTest(commit=commit):
                self.git(self.work, "reset", "-q", "--hard", commit)
                self.repo.restore(self.old, local, advanced=False)
                self.assertEqual((self.repo.head(), self.read()), (self.old, COMPOSE.replace("/mnt", "/video")))

    def test_stale_lock(self) -> None:
        lock = self.work / ".git" / "index.lock"
        lock.touch()
        os.utime(lock, (time.time() - 600,) * 2)
        self.repo.restore(self.old, "", advanced=False)
        self.assertFalse(lock.exists())

    def test_runs_as_owner(self) -> None:
        with mock.patch.object(os, "geteuid", return_value=0), \
                mock.patch.object(subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            self.repo.git("status")
        stat = self.work.stat()
        self.assertEqual((run.call_args.kwargs["user"], run.call_args.kwargs["group"]), (stat.st_uid, stat.st_gid))


class GithubTest(unittest.TestCase):
    def test_origin(self) -> None:
        for url in ("https://github.com/o/r.git", "https://github.com/o/r", "https://user:tok@github.com/o/r.git",
                    "git@github.com:o/r.git", "ssh://git@github.com/o/r.git"):
            with self.subTest(url=url):
                self.assertEqual(github.parse_origin(url), ("o", "r"))
        with self.assertRaises(github.GithubError) as caught:
            github.parse_origin("https://user:secret@example.com/o/r")
        self.assertNotIn("secret", str(caught.exception))

    def ci(self, runs: list) -> str:
        reply = io.BytesIO(json.dumps({"workflow_runs": runs}).encode())
        with mock.patch.object(github.urllib.request, "urlopen", return_value=reply):
            return github.ci_result("o", "r", "abc")

    def test_ci_result(self) -> None:
        self.assertEqual(self.ci([]), "pending")
        self.assertEqual(self.ci([{"status": "in_progress", "conclusion": None}]), "pending")
        self.assertEqual(self.ci([{"status": "completed", "conclusion": "success"}]), "success")
        for bad in ("failure", "cancelled", "timed_out"):
            self.assertEqual(self.ci([{"status": "completed", "conclusion": bad}]), "failed")

    def test_unreachable(self) -> None:
        with mock.patch.object(github.urllib.request, "urlopen", side_effect=OSError("x")), \
                self.assertRaises(github.GithubError):
            github.ci_result("o", "r", "abc")
        with mock.patch.object(github, "TEST_GIT_URL", "/nonexistent"), self.assertRaises(github.GithubError):
            github.latest_commit("o", "r")


class WatchTest(GitCase):
    def setUp(self) -> None:
        super().setUp()
        self.git(self.work, "remote", "set-url", "origin", "https://github.com/o/r.git")
        self.watcher = watch.Watcher.__new__(watch.Watcher)
        self.watcher.image_interval, self.watcher.skipped, self.watcher.logged = 86400, ("", 0.0), ""
        self.watcher.project = sdocker.Project("p", str(self.work), [])
        self.watcher.info = {"Image": "sha256:u"}
        self.watcher.runner = "p-self-update"
        self.watcher.follow = lambda: None
        self.launched: list[tuple] = []
        self.code = 0
        self.watcher.launch = lambda *a: self.launched.append(a) or self.code
        self.state = State(self.work)
        self.state.save(images_checked_at=time.time())
        self.ci = "success"
        for patch in (mock.patch.object(watch, "REPO_DIR", str(self.work)),
                      mock.patch.object(github, "TEST_GIT_URL", str(self.origin)),
                      mock.patch.object(github, "ci_result", side_effect=lambda *_: self.ci)):
            patch.start()
            self.addCleanup(patch.stop)

    def tick(self) -> list[tuple]:
        self.launched.clear()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.watcher.tick()
        self.out = out.getvalue()
        return list(self.launched)

    def test_up_to_date(self) -> None:
        self.assertEqual(self.tick(), [])

    def test_ci(self) -> None:
        new = self.commit({"app.py": "2\n"})
        for ci, expected in (("pending", []), ("failed", []), ("success", [("main", new)])):
            with self.subTest(ci=ci):
                self.ci = ci
                self.assertEqual(self.tick(), expected)

    def test_failed_commit(self) -> None:
        bad = self.commit({"app.py": "2\n"})
        self.state.save(failed_commit=bad)
        self.assertEqual(self.tick(), [])
        good = self.commit({"app.py": "3\n"})
        self.assertEqual(self.tick(), [("main", good)])

    def test_skipped_commit_is_retried_later(self) -> None:
        self.commit({"app.py": "2\n"})
        self.code = 1
        self.assertEqual(len(self.tick()), 1)
        self.assertEqual(self.tick(), [])
        self.watcher.skipped, self.code = ("", 0.0), 137
        self.assertEqual([len(self.tick()), len(self.tick())], [1, 1])   # 強制終了は見送りではない
        self.code = 1
        self.tick()
        self.watcher.skipped = (self.watcher.skipped[0], 0)
        self.assertEqual(len(self.tick()), 1)

    def test_pulled_by_hand(self) -> None:
        new = self.commit({"app.py": "2\n"})
        self.state.save(deployed=self.old)
        self.git(self.work, "pull", "-q", str(self.origin), "main")
        self.assertEqual(self.tick(), [("main", new)])

    def test_interrupted_first(self) -> None:
        self.state.save(run={"kind": "main"})
        self.commit({"app.py": "2\n"})
        self.assertEqual(self.tick(), [("recover",)])

    def test_images_after_main(self) -> None:
        new = self.commit({"app.py": "2\n"})
        self.state.save(images_checked_at=0)
        self.assertEqual(self.tick(), [("main", new), ("images",)])

    def test_images_even_if_github_is_down(self) -> None:
        self.state.save(images_checked_at=0)
        with mock.patch.object(github, "TEST_GIT_URL", "/nonexistent"):
            self.assertEqual(self.tick(), [("images",)])
        self.assertIn("WARNING", self.out)

    def test_broken_state(self) -> None:
        self.state.path.write_text("{")
        self.assertEqual(self.tick(), [("images",)])

    def test_runner_args(self) -> None:
        args = self.watcher.runner_args("main", "abc")
        self.assertIn(f"{self.work}:{self.work}", args)
        self.assertIn("com.docker.compose.project=", args)
        self.assertEqual(args[args.index("sha256:u") + 1:],
                         ["python3", "/workspace/self_update_apply.py", "main", "abc"])

    def test_project(self) -> None:
        def info(files: str) -> dict:
            return {"Mounts": [{"Source": "/srv/y", "Destination": "/repo"}], "Config": {"Labels": {
                "com.docker.compose.project": "y", "com.docker.compose.project.config_files": files}}}
        project = sdocker.Project.from_container(info("/srv/y/a.yml,/srv/y/b.yml"))
        self.assertEqual((project.name, project.files), ("y", ["/srv/y/a.yml", "/srv/y/b.yml"]))
        self.assertEqual(sdocker.Project.load(project.dump()), project)
        with self.assertRaisesRegex(DockerError, "作業フォルダの外"):
            sdocker.Project.from_container(info("/srv/other/a.yml"))

    def test_interval_minimum(self) -> None:
        with mock.patch.dict(os.environ, {"X": "5"}):
            self.assertEqual(watch.env_seconds("X", 600, 300), 300)
        with mock.patch.dict(os.environ, {"X": "a"}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(watch.env_seconds("X", 600, 300), 600)


BUILT = ("api", "dispatcher", "browser", "web", "updater")
EXTERNAL = ("redis", "pot-provider", "docker-proxy", "cloudflare", "redis-insight", "extra")


class FakeDocker:
    """イメージの名前と ID、サービスのコンテナだけを持つ、偽の docker と compose。"""

    def __init__(self) -> None:
        self.serial = itertools.count()
        self.tags = {self.name(s): f"sha256:{s}-1" for s in (*BUILT, *EXTERNAL)}
        self.containers = {s: self.new(s) for s in (*BUILT, *EXTERNAL)}
        self.remote = {s: f"sha256:{s}-1" for s in EXTERNAL}   # 配布元にある版
        self.calls: list[str] = []
        self.fail: set[str] = set()        # 失敗させる呼び出しの先頭
        self.bad_images: set[str] = set()  # 起動しないイメージ
        self.replies: dict[str, str] = {}
        self.networks: dict = {}

    @staticmethod
    def name(service: str) -> str:
        return f"p-{service}" if service in BUILT else f"{service}:latest"

    def new(self, service: str) -> dict:
        n = next(self.serial)
        return {"Id": f"{service}#{n}", "Image": self.tags[self.name(service)],
                "State": {"Running": True, "Restarting": False, "StartedAt": n}}

    # docker

    def docker(self, *args: str, check: bool = True, timeout: int = 0) -> str:
        self.calls.append(" ".join(args))
        if args[0] == "tag":
            self.tags[args[2]] = self.tags.get(args[1], args[1])
        elif args[:2] == ("image", "rm"):
            self.tags.pop(args[2], None)
        elif args[0] == "cp" and ":" in args[1]:
            Path(args[2]).write_text("dump")
        return ""

    def image_id(self, name: str) -> str:
        return self.tags.get(name, "")

    # compose

    def config(self) -> dict:
        return {"services": {s: {"image": self.name(s)} for s in self.containers}, "networks": self.networks}

    def services(self) -> dict:
        return {s: (self.name(s), s in EXTERNAL) for s in self.containers}

    def container(self, service: str) -> dict | None:
        info = self.containers.get(service)
        if info and info["Image"] in self.bad_images:
            info["State"]["Running"] = False
        return info

    def run(self, *args: str) -> None:
        self.calls.append("compose " + " ".join(args))
        named = [a for a in args[1:] if a in self.containers]
        if any(self.calls[-1].startswith(f"compose {f}") for f in self.fail):
            msg = f"{args[0]} に失敗"
            raise DockerError(msg)
        if args[0] == "build":
            for s in named or BUILT:
                self.tags[self.name(s)] = f"sha256:{s}-2"
        elif args[0] == "pull" and named:
            self.tags[self.name(named[0])] = self.remote[named[0]]
        elif args[0] == "stop":
            for s in named:
                self.containers[s]["State"]["Running"] = False
        elif args[0] == "restart":
            for s in named:
                self.containers[s]["State"].update(Running=True, StartedAt=next(self.serial))
        elif args[0] == "up":
            for s in named or list(self.containers):
                if self.containers[s]["Image"] != self.tags[self.name(s)]:
                    self.containers[s] = self.new(s)
                self.containers[s]["State"]["Running"] = True

    def exec(self, service: str, *command: str) -> str:
        text = " ".join(command)
        for key, reply in self.replies.items():
            if key in f"{service} {text}":
                if reply == "ERROR":
                    raise DockerError(key)
                return reply
        if "eval" in command:
            return "0\n0\n"
        if "save" in command:
            return "OK\n"
        if "/session" in text:
            return '{"state": "idle"}'
        return "0"

    def read(self, *_: str) -> str:
        return "Registered tunnel connection"

    def images(self) -> dict[str, str]:
        return {s: c["Image"].rpartition("-")[2] for s, c in self.containers.items()}


class FakeTime:
    """待つ処理を、実際には待たずに進める。"""

    def __init__(self) -> None:
        self.now = 1000.0
        self.on_sleep = lambda: None

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        self.on_sleep()


class ApplyTest(GitCase):
    def setUp(self) -> None:
        super().setUp()
        self.git(self.work, "remote", "set-url", "origin", "https://github.com/o/r.git")
        self.edit()
        self.d, self.time = FakeDocker(), FakeTime()
        for patch in (mock.patch.object(apply, "Compose", lambda _: self.d),
                      mock.patch.object(apply, "docker", self.d.docker),
                      mock.patch.object(apply, "image_id", self.d.image_id),
                      mock.patch.object(stack, "docker", self.d.docker),
                      mock.patch.object(stack, "time", self.time),
                      mock.patch.object(github, "TEST_GIT_URL", str(self.origin))):
            patch.start()
            self.addCleanup(patch.stop)

    def run_applier(self, command: str, *args: str) -> dict:
        applier = apply.Applier(sdocker.Project("p", str(self.work), []), 3600)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                getattr(applier, command)(*args)
            finally:
                self.out = out.getvalue()
        return State(self.work).data

    def changed(self) -> set[str]:
        return {s for s, v in self.d.images().items() if v != "1"}

    def assert_original(self) -> None:
        self.assertEqual(self.changed(), set())
        self.assertEqual(self.repo.head(), self.old)
        self.assertEqual(self.read(), COMPOSE.replace("/mnt", "/video"))
        self.assertTrue(all(stack.is_running(c) for c in self.d.containers.values()))

    def index(self, start: str) -> int:
        return next(i for i, c in enumerate(self.d.calls) if c.startswith(start))

    # main

    def test_main(self) -> None:
        new = self.commit({"app.py": "2\n"})
        state = self.run_applier("main", new)
        self.assertEqual(self.changed(), set(BUILT))
        self.assertEqual((state["deployed"], self.repo.head()), (new, new))
        self.assertIn("save: /video", self.read())
        self.assertNotIn("run", state)
        self.assertIn(f"{self.old[:12]} -> {new[:12]}", state["last"])

    def test_main_touches_only_changed(self) -> None:
        """compose の版が違うと、変わっていないものまで作り直されるため、名前で絞る。"""
        self.run_applier("main", self.commit({"app.py": "2\n"}))
        up = next(c for c in self.d.calls if c.startswith("compose up"))
        self.assertEqual(set(up.split("--no-deps ")[1].split()), set(BUILT))
        run = self.d.run

        def pulled(*args: str) -> None:
            run(*args)
            self.d.networks = {"default": {"name": "x"}}
        self.d.run = pulled
        self.d.calls.clear()
        self.run_applier("main", self.commit({"app.py": "3\n"}))
        self.assertIn("compose up -d --no-build --remove-orphans", self.d.calls)

    def test_main_pulled_by_hand(self) -> None:
        """git pull だけされていると、前の定義が分からない。すべてを compose に任せる。"""
        new = self.commit({"app.py": "2\n"})
        State(self.work).save(deployed=self.old)
        self.take(new)
        self.assertEqual(self.run_applier("main", new)["deployed"], new)
        self.assertIn("compose up -d --no-build --remove-orphans", self.d.calls)

    def test_main_pulls_only_missing(self) -> None:
        self.release("cloudflare")
        self.d.tags["extra:latest"] = ""
        self.d.remote["extra"] = "sha256:extra-2"
        self.run_applier("main", self.commit({"app.py": "2\n"}))
        self.assertEqual([c for c in self.d.calls if c.startswith("compose pull")], ["compose pull extra"])
        self.assertEqual(self.changed(), {*BUILT, "extra"})

    def test_main_build_failure(self) -> None:
        new = self.commit({"app.py": "2\n"})
        self.d.fail = {"build"}
        ids = {s: c["Id"] for s, c in self.d.containers.items()}
        state = self.run_applier("main", new)
        self.assert_original()
        self.assertEqual(ids, {s: c["Id"] for s, c in self.d.containers.items()})
        self.assertEqual(state["failed_commit"], new)

    def test_main_start_failure(self) -> None:
        for case in ("起動しない", "応答しない"):
            with self.subTest(case):
                new = self.commit({"app.py": case})
                if case == "起動しない":
                    self.d.bad_images = {"sha256:api-2"}
                else:
                    self.d.bad_images = set()
                    self.d.exec = lambda s, *c: FakeDocker.exec(self.d, s, *c) if s != "web" \
                        or self.d.images()["web"] == "1" else self.fail_exec()
                state = self.run_applier("main", new)
                self.assert_original()
                self.assertEqual(state["failed_commit"], new)
                self.assertIn("失敗", state["last"])

    @staticmethod
    def fail_exec() -> str:
        msg = "応答しない"
        raise DockerError(msg)

    def test_main_ignores_already_broken_service(self) -> None:
        self.d.containers["redis-insight"]["Image"] = "sha256:broken"
        self.d.bad_images = {"sha256:broken"}
        self.d.tags["redis-insight:latest"] = "sha256:broken"
        new = self.commit({"app.py": "2\n"})
        self.assertEqual(self.run_applier("main", new)["deployed"], new)

    def test_main_conflict_leaves_no_run(self) -> None:
        new = self.commit({"compose.yml": COMPOSE.replace("/mnt", "/other")})
        with self.assertRaises(RepoError):
            self.run_applier("main", new)
        self.assert_original()
        self.assertNotIn("run", State(self.work).data)
        self.assertEqual(self.d.calls, [])

    def test_main_replaces_redis(self) -> None:
        """新しい指定で Redis のイメージが変わる。失敗したら、写しを戻してから元の版で起動する。"""
        new = self.commit({"app.py": "2\n"})
        run = self.d.run

        def pulled(*args: str) -> None:
            run(*args)
            if args[0] == "build":
                self.d.tags["redis:latest"] = "sha256:redis-2"
        self.d.run = pulled
        self.d.bad_images = {"sha256:web-2"}
        self.run_applier("main", new)
        self.assert_original()
        self.assertLess(self.index("compose stop api dispatcher"), self.index("cp redis#"))
        self.assertLess(self.index("cp redis#"), self.index("compose up"))
        self.assertTrue(any(c.startswith("cp /") and c.endswith(":/data/dump.rdb") for c in self.d.calls))
        self.assertFalse((self.work / ".git/ytdlp-updater/redis.rdb").exists())

    # 途中で止まる

    def test_recover_main(self) -> None:
        """どの段階で止まっても元に戻り、3 回続いたら諦める。"""
        new = self.commit({"app.py": "2\n"})
        image_id = self.d.image_id   # 新しい指定で Redis も変わる
        self.d.run = lambda *a, run=self.d.run: (run(*a), a[0] == "build" and self.d.tags.update(
            {"redis:latest": "sha256:redis-2"}))
        self.assertEqual(image_id("redis:latest"), "sha256:redis-1")
        for count, stage in enumerate(("build", "stop", "up"), 1):
            with self.subTest(stage):
                run = self.d.run

                def killed(*args: str, stage: str = stage, run: object = run) -> None:
                    run(*args)
                    if args[0] == stage:
                        raise KeyboardInterrupt
                with mock.patch.object(self.d, "run", killed), self.assertRaises(KeyboardInterrupt):
                    self.run_applier("main", new)
                state = self.run_applier("recover")
                self.assert_original()
                self.assertNotIn("run", state)
                self.assertEqual(state.get("failed_commit"), new if count == 3 else None)

    def test_recover_after_verified(self) -> None:
        new = self.commit({"app.py": "2\n"})
        with mock.patch.object(apply.Applier, "finish_main", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.run_applier("main", new)
        self.assertEqual(self.run_applier("recover")["deployed"], new)
        self.assertEqual(self.changed(), set(BUILT))

    # 外部のイメージ

    def release(self, *services: str) -> None:
        self.d.remote.update({s: f"sha256:{s}-2" for s in services})

    def test_images_none(self) -> None:
        state = self.run_applier("images")
        self.assertEqual(self.changed(), set())
        self.assertFalse(any(c.startswith("compose up") for c in self.d.calls))
        self.assertAlmostEqual(state["images_checked_at"], time.time(), delta=60)

    def test_images_one_by_one(self) -> None:
        self.release("cloudflare", "redis-insight", "extra")
        self.d.bad_images = {"sha256:redis-insight-2"}
        state = self.run_applier("images")
        self.assertEqual(self.changed(), {"cloudflare", "extra"})
        self.assertEqual(state["failed_images"], {"redis-insight": "sha256:redis-insight-2"})
        # 同じ版は試さず、さらに新しい版は試す
        self.d.calls.clear()
        self.run_applier("images")
        self.assertFalse(any(c.startswith("compose up") for c in self.d.calls))
        self.assertEqual(self.d.tags["redis-insight:latest"], "sha256:redis-insight-1")
        self.d.remote["redis-insight"] = "sha256:redis-insight-3"
        self.assertEqual(self.run_applier("images")["failed_images"], {})
        self.assertEqual(self.d.images()["redis-insight"], "3")

    def test_images_pull_failure(self) -> None:
        self.release("cloudflare", "extra")
        self.d.fail = {"pull --quiet cloudflare"}
        self.run_applier("images")
        self.assertEqual(self.changed(), {"extra"})

    def test_images_stopped_service_stays_stopped(self) -> None:
        self.release("extra")
        self.d.containers["extra"]["State"]["Running"] = False
        self.run_applier("images")
        self.assertFalse(self.d.containers["extra"]["State"]["Running"])

    def test_cloudflare_must_connect(self) -> None:
        self.release("cloudflare")
        self.d.read = lambda *_: "Registered tunnel connection" if self.d.images()["cloudflare"] == "1" else ""
        self.run_applier("images")
        self.assertEqual(self.changed(), set())
        self.d.read = lambda *_: ""   # 前からつながっていなければ、動き続けることだけを見る
        self.d.remote["cloudflare"] = "sha256:cloudflare-3"
        self.run_applier("images")
        self.assertEqual(self.changed(), {"cloudflare"})

    def test_pot_provider_with_plugin(self) -> None:
        self.release("pot-provider")
        self.run_applier("images")
        self.assertEqual(self.changed(), {"pot-provider", "api", "dispatcher"})
        self.assertIn("compose build --pull --no-cache api dispatcher", self.d.calls)

    def test_pot_provider_reverted_together(self) -> None:
        self.release("pot-provider")
        for setup in ({"fail": {"build"}}, {"fail": set(), "bad_images": {"sha256:dispatcher-2"}}):
            with self.subTest(setup):
                vars(self.d).update(setup)
                self.run_applier("images")
                self.assert_original()
                self.assertEqual(self.d.tags["pot-provider:latest"], "sha256:pot-provider-1")

    def test_docker_proxy_restarts_dispatcher(self) -> None:
        self.release("docker-proxy")
        self.run_applier("images")
        self.assertIn("compose restart --no-deps dispatcher", self.d.calls)

    def test_redis(self) -> None:
        self.release("redis")
        self.run_applier("images")
        self.assertEqual(self.changed(), {"redis"})
        order = [self.index(c) for c in ("compose stop api dispatcher", "cp redis#", "compose up",
                                         "compose restart --no-deps api dispatcher")]
        self.assertEqual(order, sorted(order))
        self.assertFalse((self.work / ".git/ytdlp-updater/redis.rdb").exists())
        self.assertTrue(all(stack.is_running(c) for c in self.d.containers.values()))

    def test_redis_data_must_survive(self) -> None:
        """新しい Redis が空で起動したら、元に戻す。最近の公式のイメージで実際に起きた。"""
        self.release("redis")
        size = FakeDocker.exec
        self.d.exec = lambda s, *c: size(self.d, s, *c) if "dbsize" not in c \
            else "5" if self.d.images()["redis"] == "1" else "0"
        self.assertIn("redis は失敗して", self.run_applier("images")["last"])
        self.assert_original()

    def test_redis_reverted_with_data(self) -> None:
        self.release("redis")
        self.d.bad_images = {"sha256:redis-2"}
        self.run_applier("images")
        self.assert_original()
        restore = next(i for i, c in enumerate(self.d.calls) if c.startswith("cp /"))
        self.assertLess(self.index("stop redis#"), restore)
        ups = [i for i, c in enumerate(self.d.calls) if c.startswith("compose up")]
        self.assertTrue(ups[0] < restore < ups[1])

    def test_recover_images(self) -> None:
        self.release("cloudflare", "redis")
        wait = stack.Stack.wait_idle
        with mock.patch.object(stack.Stack, "wait_idle", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.run_applier("images")
        self.assertIs(stack.Stack.wait_idle, wait)
        self.assertNotIn("run", self.run_applier("recover"))
        self.assert_original()
        self.assertEqual(self.d.tags["redis:latest"], "sha256:redis-1")

    # 待ち方

    def wait(self, replies: dict[str, str], after: float) -> float:
        """after 秒後に作業が終わるとして、待った秒数を返す。"""
        self.d.replies = dict(replies)
        start = self.time.now
        self.time.on_sleep = lambda: self.time.now - start >= after and self.d.replies.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            stack.Stack(self.d).wait_idle(3600)
        return self.time.now - start

    def test_wait(self) -> None:
        self.assertEqual(self.wait({}, 0), 0)
        login = {"browser python3": '{"state": "running"}'}
        for name, replies in {"ダウンロード": {"eval": "1\n0\n"}, "解析": {"eval": "0\n1\n"}, "ログイン": login}.items():
            with self.subTest(name):
                self.assertEqual(self.wait(replies, 100), 100)
        with self.subTest("上限を過ぎたら、ダウンロードだけは待たない"):
            self.assertEqual(self.wait({"eval": "1\n0\n"}, 9000), 3600)
            self.assertEqual(self.wait({"eval": "0\n1\n"}, 9000), 9000)
            self.assertEqual(self.wait(login, 9000), 9000)
        with self.subTest("読めないときは作業中とみなす"):
            self.assertEqual(self.wait({"eval": "ERROR"}, 100), 100)
            self.assertEqual(self.wait({"browser python3": "ERROR"}, 100), 100)
        with self.subTest("コンテナが動いていなければ待たない"):
            self.d.containers["redis"]["State"]["Running"] = False
            self.assertEqual(self.wait({"eval": "ERROR"}, 100), 0)


class SecretTest(unittest.TestCase):
    def test_compose_error_hides_output(self) -> None:
        """compose の設定には .env の値が入る。失敗の理由にも出さない。"""
        result = mock.Mock(returncode=1, stdout="token-secret", stderr="token-secret")
        with mock.patch.object(sdocker.subprocess, "run", return_value=result):
            compose = sdocker.Compose(sdocker.Project("p", "/srv/y", ["/srv/y/a.yml"]))
            with self.assertRaises(DockerError) as caught:
                compose.services()
        self.assertNotIn("secret", str(caught.exception))

    def test_env_does_not_override_dotenv(self) -> None:
        with mock.patch.dict(os.environ, {"SELF_UPDATE_INTERVAL": "1", "TZ": "X"}), \
                mock.patch.object(sdocker.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="")) as run:
            sdocker.Compose(sdocker.Project("p", "/srv/y", []))
        self.assertLessEqual({"SELF_UPDATE_INTERVAL", "TZ"} & set(run.call_args.kwargs["env"]), set())


if __name__ == "__main__":
    unittest.main()
