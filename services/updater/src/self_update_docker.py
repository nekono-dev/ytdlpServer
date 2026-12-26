"""docker と docker compose の呼び出し。

compose の設定には .env の値 (Tunnel のトークンなど) が入るため、中身も、読み取りの失敗の出力も表示しない。
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

PROFILE = "auto-update"
SERVICE = "updater"


class DockerError(Exception):
    pass


def docker(*args: str, check: bool = True, timeout: int = 600) -> str:
    """docker を実行し、標準出力を返す。"""
    try:
        proc = subprocess.run(["docker", *args], capture_output=True, text=True,  # noqa: S607
                              timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        msg = f"docker {args[0]} が {timeout} 秒で終わりませんでした"
        raise DockerError(msg) from None
    if check and proc.returncode:
        msg = f"docker {args[0]} に失敗しました: {proc.stderr.strip()[-500:]}"
        raise DockerError(msg)
    return proc.stdout


def inspect(container: str) -> dict:
    return json.loads(docker("container", "inspect", container))[0]


def image_id(name: str) -> str:
    return docker("image", "inspect", "--format", "{{.Id}}", name, check=False).strip()


@dataclass(frozen=True)
class Project:
    """利用者が compose をどう起動したか。自分のコンテナのラベルから知る。"""

    name: str
    directory: str
    files: list[str]
    env_files: list[str] = field(default_factory=list)

    @classmethod
    def from_container(cls, info: dict) -> Project:
        labels = info["Config"]["Labels"]
        prefix = "com.docker.compose.project"
        directory = next(m["Source"] for m in info["Mounts"] if m["Destination"] == "/repo")
        project = cls(labels[prefix], directory, labels[f"{prefix}.config_files"].split(","),
                      [f for f in labels.get(f"{prefix}.environment_file", "").split(",") if f])
        for path in [*project.files, *project.env_files]:
            if not Path(path).is_relative_to(directory):
                msg = f"作業フォルダの外のファイルを使う構成は、自動で更新できません: {path}"
                raise DockerError(msg)
        return project

    def dump(self) -> str:
        return json.dumps(self.__dict__)

    @classmethod
    def load(cls, text: str) -> Project:
        return cls(**json.loads(text))


class Compose:
    def __init__(self, project: Project) -> None:
        self.project = project
        self._base = ["docker", "compose", "-p", project.name, "--project-directory", project.directory]
        for path in project.files:
            self._base += ["-f", path]
        for path in project.env_files:
            self._base += ["--env-file", path]
        # シェルの環境変数は .env より優先されるため、compose に関係するものだけを渡す
        self._env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME") or k.startswith("DOCKER_")}
        # ビルドの来歴を付けると、中身が同じでも毎回イメージの ID が変わり、変わったサービスを見分けられない
        self._env["BUILDX_NO_DEFAULT_ATTESTATIONS"] = "1"
        try:
            enabled = SERVICE in self.read("config", "--services").split()
        except DockerError:
            enabled = False   # 取り込みの途中で compose ファイルが壊れていても、元に戻せるようにする
        if not enabled:
            self._base += ["--profile", PROFILE]   # .env ではなく --profile で有効にしている

    def read(self, *args: str, timeout: int = 60) -> str:
        """出力を返す。失敗したら DockerError。"""
        try:
            proc = subprocess.run([*self._base, *args], capture_output=True, text=True, env=self._env,
                                  cwd=self.project.directory, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            msg = f"docker compose {args[0]} が {timeout} 秒で終わりませんでした"
            raise DockerError(msg) from None
        if proc.returncode:
            msg = f"docker compose {args[0]} に失敗しました"
            raise DockerError(msg)
        return proc.stdout

    def run(self, *args: str, env: dict[str, str] | None = None) -> None:
        """出力をそのままログに流す。失敗したら DockerError。"""
        print("INFO: docker compose", *args, flush=True)
        proc = subprocess.run([*self._base, "--progress", "plain", *args], env={**self._env, **(env or {})},
                              cwd=self.project.directory, stdin=subprocess.DEVNULL,
                              stderr=subprocess.STDOUT, check=False)
        if proc.returncode:
            msg = f"docker compose {args[0]} に失敗しました"
            raise DockerError(msg)

    def config(self) -> dict:
        """読み込んだ設定の全体。.env の値を含むため、表示も保存もしない。"""
        return json.loads(self.read("config", "--format", "json"))

    def services(self) -> dict[str, tuple[str, bool]]:
        """サービスごとの、イメージの名前と、外部のイメージかどうか。"""
        config = self.config()["services"]
        return {name: (s.get("image") or f"{self.project.name}-{name}", "build" not in s)
                for name, s in config.items()}

    def container(self, service: str) -> dict | None:
        """サービスのコンテナの情報。無ければ None。"""
        found = self.read("ps", "-a", "-q", service).split()
        return inspect(found[0]) if found else None

    def exec(self, service: str, *command: str) -> str:
        return self.read("exec", "-T", service, *command)
