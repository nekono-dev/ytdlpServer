"""作業フォルダの Git の操作。手元の変更を保ったまま、コミットを進める・戻す。

利用者の stash の一覧には触れない。git は作業フォルダの持ち主の権限で動かす。
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

LOCAL_REF = "refs/ytdlp-updater/local"             # 取り込む前の手元の変更
RESTORE_REF = "refs/ytdlp-updater/before-restore"  # 元に戻す前の手元の変更
STALE_LOCK = 60


class RepoError(Exception):
    """取り込めないため、見送る理由。"""


class Repo:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if not (self.path / ".git").is_dir():
            msg = f"Git で取得した作業フォルダではありません: {self.path}"
            raise RepoError(msg)

    def git(self, *args: str, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
        stat = self.path.stat()
        owner = {} if os.geteuid() != 0 else {"user": stat.st_uid, "group": stat.st_gid, "extra_groups": []}
        proc = subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",  # noqa: S607
             "-c", "user.name=ytdlp-updater", "-c", "user.email=updater@localhost", *args],
            cwd=self.path, capture_output=True, text=True, check=False,
            env={"PATH": os.environ["PATH"], "HOME": "/nonexistent", "LC_ALL": "C",
                 "GIT_TERMINAL_PROMPT": "0"}, **owner)
        if proc.returncode not in ok:
            msg = f"git {args[0]} に失敗しました: {(proc.stderr or proc.stdout).strip()}"
            raise RepoError(msg)
        return proc

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").stdout.strip()

    def origin(self) -> str:
        return self.git("config", "--get", "remote.origin.url").stdout.strip()

    def fetch(self, url: str) -> None:
        self.git("fetch", "--no-tags", url, "+refs/heads/main:refs/remotes/origin/main")

    def snapshot(self, ref: str) -> str:
        """手元の変更の写しを ref に残し、その ID を返す。変更が無ければ空。"""
        commit = self.git("stash", "create", "ytdlp-updater").stdout.strip()
        if commit:
            self.git("update-ref", ref, commit)
        return commit

    def conflicts(self, base: str, onto: str, local: str) -> list[str]:
        """base の上の変更 local を onto に当てたときに、ぶつかるファイル。作業フォルダは変えない。"""
        proc = self.git("merge-tree", "--write-tree", "--name-only", "--no-messages",
                        f"--merge-base={base}", onto, local, ok=(0, 1))
        return proc.stdout.split("\n\n")[0].splitlines()[1:] if proc.returncode else []

    def check(self, target: str) -> str:
        """target へ進められることを確かめる。手元の変更の写しの ID を返す。"""
        branch = self.git("symbolic-ref", "--short", "-q", "HEAD", ok=(0, 1)).stdout.strip()
        if branch != "main":
            msg = f"main ブランチではありません: {branch or '(ブランチなし)'}"
            raise RepoError(msg)
        head = self.head()
        if self.git("merge-base", "--is-ancestor", head, target, ok=(0, 1)).returncode:
            msg = "main に無いコミットが、作業フォルダにあります"
            raise RepoError(msg)
        local = self.snapshot(LOCAL_REF)
        files = self.conflicts(head, target, local) if local else []
        if files:
            msg = "手元の変更が、main の変更とぶつかります: " + ", ".join(files)
            raise RepoError(msg)
        return local

    def advance(self, target: str, local: str) -> None:
        """target へ進め、手元の変更を当て直す。進められなければ、元のままにして RepoError。"""
        head = self.head()
        if head == target:
            return
        self.git("reset", "--hard", head)
        try:
            self.git("merge", "--ff-only", target)
            self._apply(local)
        except RepoError:
            self.git("reset", "--hard", head)
            self._apply(local)
            raise

    def restore(self, commit: str, local: str, *, advanced: bool) -> None:
        """commit と手元の変更に戻す。

        advanced は、取り込みが終わっていたか。終わっていれば、その後に利用者が加えた変更も引き継ぐ。
        """
        lock = self.path / ".git" / "index.lock"
        if lock.exists() and time.time() - lock.stat().st_mtime > STALE_LOCK:
            lock.unlink()   # git の途中で止まったときに残ったもの
        head = self.head()
        current = self.snapshot(RESTORE_REF)
        if advanced and head != commit:
            if not current or not self.conflicts(head, commit, current):
                local = current
            else:
                print("WARNING: 更新の後に加えた変更は当て直せないため、", RESTORE_REF, "に残します")
        elif advanced:
            local = current
        self.git("reset", "--hard", commit)
        self._apply(local)

    def _apply(self, local: str) -> None:
        if local:
            self.git("stash", "apply", local)
