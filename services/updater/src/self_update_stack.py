"""動いているコンテナの状態。作業中か、起動できたか、入れ替えの前後に要る処理。"""
from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from self_update_docker import DockerError, docker

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

    from self_update_docker import Compose

POLL = 10
START_TIMEOUT = 120
STABLE = 15   # 起動し直しを繰り返していないとみなすまでの秒数
WAIT_LOG = 3600
IDLE_LOGIN = ("idle",)   # browser の session.py の状態のうち、操作していないもの

# 実行待ちと実行中のダウンロードの数、解析中の受け付けの数
WORK_SCRIPT = """
local n = redis.call('llen', 'ytdlp:queue')
n = n + #redis.call('keys', 'ytdlp:processing:*') + #redis.call('keys', 'ytdlp:jobs:in_progress:*')
local p = 0
for _, k in ipairs(redis.call('keys', 'ytdlp:intakes:*')) do
  if redis.call('hget', k, 'status') == 'probing' then p = p + 1 end
end
return {n, p}
"""
GET = "import sys,urllib.request as u;sys.stdout.write(u.urlopen(sys.argv[1],timeout=5).read().decode())"


def is_running(info: dict | None) -> bool:
    return bool(info) and info["State"]["Running"] and not info["State"]["Restarting"]


class Stack:
    def __init__(self, compose: Compose) -> None:
        self.compose = compose

    def busy(self) -> tuple[bool, bool]:
        """(ダウンロード, 解析かログイン操作) が残っているか。読めなければ残っているとみなす。

        コンテナ自体が動いていなければ、途切れさせる作業は無い。
        """
        downloads = probing = login = False
        try:
            if is_running(self.compose.container("redis")):
                counts = self.compose.exec("redis", "redis-cli", "--raw", "eval", WORK_SCRIPT, "0").split()
                downloads, probing = int(counts[0]) > 0, int(counts[1]) > 0
        except (DockerError, ValueError, IndexError):
            downloads = probing = True
        try:
            if is_running(self.compose.container("browser")):
                session = self.compose.exec("browser", "python3", "-c", GET, "http://127.0.0.1:8080/session")
                login = json.loads(session)["state"] not in IDLE_LOGIN
        except (DockerError, ValueError, KeyError):
            login = True
        return downloads, probing or login

    def wait_idle(self, max_wait: int) -> None:
        """作業が無くなるまで待つ。max_wait 秒を過ぎたら、ダウンロードだけは待たない。"""
        started = time.monotonic()
        logged = None
        while True:
            downloads, others = self.busy()
            waited = time.monotonic() - started
            if not others and (not downloads or waited >= max_wait):
                if downloads:
                    print("WARNING: 待つ上限を過ぎたため、ダウンロードを中断して入れ替えます (後で再び実行します)")
                return
            if logged is None or waited - logged >= WAIT_LOG:
                print("INFO: ダウンロード・解析・ログイン操作が終わるのを待っています", flush=True)
                logged = waited
            time.sleep(POLL)

    def running(self, services: Iterable[str]) -> list[str]:
        return [s for s in services if is_running(self.compose.container(s))]

    def wait_started(self, services: list[str], check: Callable[[], bool]) -> None:
        """services が起動し直さずに動き続け、check も通るまで待つ。時間切れなら DockerError。"""
        deadline = time.monotonic() + START_TIMEOUT
        since, seen, bad = time.monotonic(), None, ""
        while True:
            infos = {s: self.compose.container(s) for s in services}
            bad = ", ".join(s for s, i in infos.items() if not is_running(i))
            now = [(i or {}).get("State", {}).get("StartedAt") for i in infos.values()]
            if bad or now != seen:
                since, seen = time.monotonic(), now
            elif time.monotonic() - since >= STABLE:
                if check():
                    return
                bad = "応答の確認"
            if time.monotonic() >= deadline:
                msg = f"{START_TIMEOUT} 秒待っても起動を確かめられません: {bad or '起動し直しを繰り返しています'}"
                raise DockerError(msg)
            time.sleep(2)

    def _ok(self, service: str, *command: str) -> bool:
        try:
            self.compose.exec(service, *command)
        except DockerError:
            return False
        return True

    def web_ok(self) -> bool:
        return all(self._ok("web", "wget", "-q", "-T", "5", "-O", "/dev/null", f"http://127.0.0.1{path}")
                   for path in ("/", "/jobs"))

    def redis_counts(self) -> tuple[int, int]:
        """実行待ちの件数と、キーの総数。"""
        counts = [self.compose.exec("redis", "redis-cli", "--raw", *command).strip()
                  for command in (("llen", "ytdlp:queue"), ("dbsize",))]
        return int(counts[0]), int(counts[1])

    def redis_kept(self, before: tuple[int, int]) -> bool:
        """before のときのデータが残っているか。期限で消えるキーがあるため、総数は空になっていないことだけを見る。"""
        try:
            queue, total = self.redis_counts()
        except (DockerError, ValueError):   # 読み込み中か、まだ応答しない
            return False
        return queue == before[0] and (total > 0 or before[1] == 0)

    def tunnel_connected(self) -> bool:
        info = self.compose.container("cloudflare")
        # cloudflared は標準エラーに書くため、compose でまとめて読む
        return is_running(info) and "Registered tunnel connection" in self.compose.read(
            "logs", "--no-color", "cloudflare")

    def service_ok(self, service: str) -> bool:
        """外部のイメージのサービスが、役目を果たせているか。知らないサービスは True。"""
        if service == "pot-provider":
            return self._ok("api", "python3", "-c", GET, "http://pot-provider:4416/ping")
        if service == "docker-proxy":
            return self._ok("dispatcher", "python3", "-c", GET, "http://docker-proxy:2375/containers/json")
        if service == "cloudflare":
            return self.tunnel_connected()
        if service == "redis":
            return self._ok("redis", "redis-cli", "--raw", "llen", "ytdlp:queue")
        return True

    def backup_redis(self, dest: Path) -> bool:
        """Redis のデータの写しを dest に取る。Redis が動いていなければ False。"""
        info = self.compose.container("redis")
        if not is_running(info):
            return False
        if self.compose.exec("redis", "redis-cli", "--raw", "save").strip() != "OK":
            msg = "Redis のデータを保存できません"
            raise DockerError(msg)
        dest.unlink(missing_ok=True)
        docker("cp", f"{info['Id']}:/data/dump.rdb", str(dest))
        dest.chmod(0o600)
        return True

    def restore_redis(self, source: Path) -> None:
        """止めてからデータの写しを戻す。起動は呼ぶ側が行う。"""
        info = self.compose.container("redis")
        if info and source.exists():
            docker("stop", info["Id"])   # 止めるときの保存で上書きされないよう、先に止める
            docker("cp", str(source), f"{info['Id']}:/data/dump.rdb")
