"""確認役。main と外部のイメージの新版を定期的に確かめ、実行役のコンテナを起動する。

自分自身も入れ替えの対象なので、取り込みや入れ替えはここでは行わない。
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time

import self_update_github as github
from self_update_docker import DockerError, Project, docker, inspect
from self_update_repo import Repo, RepoError
from self_update_state import State

REPO_DIR = "/repo"
MIN_INTERVAL = 300      # GitHub の、認証なしの API の上限 (1 時間 60 回) を超えないため
SKIP_RETRY = 3600       # 見送ったコミットを、もう一度試すまでの秒数
# イメージに付いた compose のラベルを引き継ぐと、compose が自分のコンテナとみなして消す
LABELS = ("project", "service", "config-hash", "container-number", "oneoff", "project.config_files",
          "project.working_dir", "project.environment_file", "version", "image", "depends_on")


def env_seconds(name: str, default: int, minimum: int = 0) -> int:
    try:
        value = int(os.environ.get(name) or default)
    except ValueError:
        print(f"WARNING: {name} が整数ではないため、{default} を使います")
        value = default
    return max(value, minimum)


class Watcher:
    def __init__(self) -> None:
        self.interval = env_seconds("SELF_UPDATE_INTERVAL", 600, 0 if github.TEST_API_URL else MIN_INTERVAL)
        self.image_interval = env_seconds("SELF_UPDATE_IMAGE_INTERVAL", 86400, 3600)
        self.info = inspect(socket.gethostname())
        self.project = Project.from_container(self.info)
        self.runner = f"{self.project.name}-self-update"
        self.skipped: tuple[str, float] = ("", 0.0)
        self.logged = ""

    def log_once(self, message: str) -> None:
        """同じ内容を、確かめるたびに繰り返さない。"""
        if message != self.logged:
            print("INFO:", message, flush=True)
            self.logged = message

    def runner_args(self, *command: str) -> list[str]:
        directory = self.project.directory
        args = ["run", "-d", "--init", "--name", self.runner,
                "-v", "/var/run/docker.sock:/var/run/docker.sock",
                "-v", f"{directory}:{directory}", "-w", directory,
                "-e", f"SELF_UPDATE_PROJECT={self.project.dump()}"]
        for label in LABELS:
            args += ["--label", f"com.docker.compose.{label}="]
        for name in ("SELF_UPDATE_MAX_WAIT", "SELF_UPDATE_TEST_GIT_URL", "SELF_UPDATE_TEST_API_URL"):
            if os.environ.get(name):
                args += ["-e", f"{name}={os.environ[name]}"]
        return [*args, self.info["Image"], "python3", "/workspace/self_update_apply.py", *command]

    def follow(self) -> int | None:
        """実行役がいれば、終わるまでログを写し、片付けて終了コードを返す。いなければ None。

        入れ替えで自分が新しくなった後も、続きから見届ける。
        """
        if not docker("ps", "-a", "-q", "--filter", f"name=^/{self.runner}$").strip():
            return None
        subprocess.run(["docker", "logs", "-f", self.runner], stderr=subprocess.STDOUT, check=False)  # noqa: S607
        code = int(docker("wait", self.runner, timeout=172800))
        docker("rm", self.runner)
        return code

    def launch(self, *command: str) -> int:
        docker(*self.runner_args(*command))
        return self.follow() or 0

    def tick(self) -> None:
        self.follow()
        if State(REPO_DIR).data.get("run"):
            self.launch("recover")
        try:
            self.check_main()
        except (github.GithubError, RepoError) as e:
            print("WARNING: main を確かめられません。次の間隔で確かめ直します:", e, flush=True)
        state = State(REPO_DIR).data
        if not state.get("run") and time.time() - state.get("images_checked_at", 0) >= self.image_interval:
            print("INFO: 外部のイメージの新版を確かめます", flush=True)
            self.launch("images")

    def check_main(self) -> None:
        state = State(REPO_DIR).data
        if state.get("run"):
            return
        repo = Repo(REPO_DIR)
        owner, name = github.parse_origin(repo.origin())
        head = repo.head()
        target = github.latest_commit(owner, name)
        short = target[:12]
        if target == head == state.get("deployed", head):
            self.log_once(f"main の最新です: {short}")
            return
        if target == state.get("failed_commit"):
            self.log_once(f"前に失敗したコミットなので、次のコミットを待ちます: {short}")
            return
        if target == self.skipped[0] and time.time() < self.skipped[1]:
            return
        result = github.ci_result(owner, name, target)
        if result != "success":
            reason = "終わるのを待っています" if result == "pending" else "失敗しているため取り込みません"
            self.log_once(f"{short} の CI が{reason}")
            return
        self.logged = ""
        if self.launch("main", target) == 1:   # 見送り。強制終了 (137 など) は、片付けた後すぐにやり直す
            self.skipped = (target, time.time() + SKIP_RETRY)

    def run(self) -> None:
        print(f"INFO: 自動更新を始めます: {self.project.name} ({', '.join(self.project.files)})")
        print("INFO: 前回の結果:", State(REPO_DIR).data.get("last", "ありません"), flush=True)
        while True:
            try:
                self.tick()
            except (DockerError, OSError, ValueError) as e:
                print("WARNING: 更新の確認に失敗しました:", e, flush=True)
            time.sleep(self.interval)


if __name__ == "__main__":
    try:
        Watcher().run()
    except (DockerError, KeyError, StopIteration) as e:
        print("ERROR: 自動更新を始められません:", repr(e), flush=True)
        time.sleep(MIN_INTERVAL)   # restart: always で、すぐに繰り返さないようにする
        sys.exit(1)
