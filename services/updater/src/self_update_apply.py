"""実行役。更新を 1 回だけ行って終わる使い捨てのコンテナで動く。

  self_update_apply.py main <コミット>   main を取り込む
  self_update_apply.py images            外部のイメージを新しくする
  self_update_apply.py recover           途中で止まった更新を元に戻す
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone

import self_update_github as github
from self_update_docker import Compose, DockerError, Project, docker, image_id
from self_update_repo import Repo, RepoError
from self_update_stack import Stack, is_running
from self_update_state import State

MAX_INTERRUPTED = 3
# 一緒に新しくするサービス。pot-provider と対になる yt-dlp の追加部品が、イメージに入っているため
TOGETHER = {"pot-provider": ["api", "dispatcher"]}
# 作り直した後に起動し直すサービス。接続が切れたままにならないようにする
RESTART_AFTER = {"docker-proxy": ["dispatcher"], "redis": ["api", "dispatcher"]}


class Applier:
    def __init__(self, project: Project, max_wait: int) -> None:
        self.project = project
        self.max_wait = max_wait
        self.repo = Repo(project.directory)
        self.state = State(project.directory)
        self.compose = Compose(project)
        self.stack = Stack(self.compose)
        self.dump = self.state.dir / "redis.rdb"

    # 記録

    def finish(self, message: str, **changes: object) -> None:
        now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        self.state.save(run=None, last=f"{now} {message}", **changes)
        print("INFO:", message, flush=True)

    # 戻すための準備

    def _tag(self, service: str) -> str:
        return f"ytdlp-self-update/{self.project.name}-{service}:previous"

    def keep_images(self, services: dict[str, tuple[str, bool]]) -> dict[str, list[str]]:
        """今動いているイメージに別名を付け、{サービス: [名前, ID]} を返す。"""
        kept = {}
        for service, (name, _) in services.items():
            info = self.compose.container(service)
            if info:
                docker("image", "rm", self._tag(service), check=False)   # 前回の残り
                docker("tag", info["Image"], self._tag(service))
                kept[service] = [name, info["Image"]]
        return kept

    def revert_images(self, kept: dict[str, list[str]]) -> None:
        for service, (name, old) in kept.items():
            if "@" not in name and image_id(name) != old:
                docker("tag", self._tag(service), name)

    def drop_images(self, services: list[str]) -> None:
        """使わなくなったイメージを消す。ほかで使っているものは Docker が拒むので残る。"""
        for service in services:
            docker("image", "rm", self._tag(service), check=False)

    def restart_dependents(self, before: dict[str, str]) -> None:
        """作り直されたサービスにつないでいて、自分は作り直されなかったものを起動し直す。"""
        after = self.container_ids(before)
        changed = {s for s in before if before[s] != after[s]}
        targets = {t for s in changed for t in RESTART_AFTER.get(s, []) if after.get(t) and t not in changed}
        if targets:
            self.compose.run("restart", "--no-deps", *sorted(targets))

    def container_ids(self, services: object) -> dict[str, str]:
        return {s: (self.compose.container(s) or {}).get("Id", "") for s in services}

    # main の取り込み

    def main(self, target: str) -> None:
        owner, name = github.parse_origin(self.repo.origin())
        self.repo.fetch(github.git_url(owner, name))
        source = self.repo.head()
        local = self.repo.check(target)
        # 手で git pull しただけなどで、動いているコンテナの定義が作業フォルダと違いうるときは、比べる元にしない
        applied = source != target and self.state.data.get("deployed", source) == source
        config = self.compose.config() if applied else None
        old = self.compose.services()
        broken = [s for s in old if s not in self.stack.running(old)]
        print(f"INFO: 更新します: {source[:12]} -> {target[:12]}", flush=True)
        self.state.save(run={"kind": "main", "from": source, "to": target, "local": local, "advanced": False,
                             "kept": self.keep_images(old), "broken": broken, "dumped": False,
                             "changed": []})
        try:
            self.repo.advance(target, local)
        except RepoError:
            self.state.save(run=None)
            raise
        self.state.step(advanced=True)
        try:
            self._replace_all(broken, config)
        except DockerError as e:
            self.fail_main(str(e))
            return
        self.state.step(verified=True)
        self.finish_main()

    def _changed(self, old: dict | None) -> list[str] | None:
        """定義かイメージが変わったサービス。すべてを compose の判断に任せるときは None。

        任せるのは、前の定義が分からないときと、ネットワークなど全体の定義が変わったとき。

        compose にも同じ判断があるが、版が違うと、変わっていないものまで作り直す (ホストの compose とは版が違う)。
        """
        new = self.compose.config()
        if old is None or any(old.get(key) != new.get(key) for key in ("networks", "volumes", "configs", "secrets")):
            return None
        changed = []
        for service, (name, _) in self.compose.services().items():
            info = self.compose.container(service)
            if not info or image_id(name) != info["Image"] or old["services"].get(service) != new["services"][service]:
                changed.append(service)
        return changed

    def _up(self, services: list[str] | None) -> None:
        """services だけを入れ替える。None ならすべて。使わなくなったサービスは、どちらでも消す。"""
        only = [] if services is None else ["--no-deps", *services]
        if services != []:
            self.compose.run("up", "-d", "--no-build", "--remove-orphans", *only)

    def _replace_all(self, broken: list[str], old: dict | None) -> None:
        self.compose.run("build", "--pull")
        services = self.compose.services()
        # compose の --policy missing は、手元にある latest も取り直すため使わない (新版の確認は images で行う)
        missing = [s for s, (name, external) in services.items() if external and not image_id(name)]
        if missing:
            self.compose.run("pull", *missing)
        self.stack.wait_idle(self.max_wait)
        changed = self._changed(old)
        self.state.step(changed=changed)
        counts = self._prepare_redis(services)
        before = self.container_ids(services)
        if counts:   # 書き込む側を動かす前に、データが残っていることを確かめる
            self.compose.run("up", "-d", "--no-build", "--no-deps", "redis")
            self.stack.wait_started(["redis"], lambda: self.stack.redis_kept(counts))
        self._up(changed)
        self.restart_dependents(before)
        # 更新の前から動いていなかったものを理由に、失敗にはしない
        self.stack.wait_started([s for s in services if s not in broken], self.stack.web_ok)

    def _prepare_redis(self, services: dict[str, tuple[str, bool]]) -> tuple[int, int] | None:
        """Redis のイメージが変わるなら、書き込む側を止めてからデータの写しを取り、件数を返す。"""
        info = self.compose.container("redis")
        if "redis" not in services or not info or image_id(services["redis"][0]) == info["Image"]:
            return None
        self.state.step(stopped=True)
        self.compose.run("stop", "api", "dispatcher")
        dumped = self.stack.backup_redis(self.dump)
        self.state.step(dumped=dumped)
        return self.stack.redis_counts() if dumped else None

    def _restore_redis(self, kept: dict[str, list[str]]) -> None:
        """新しい Redis が動いた後なら、データの写しを戻す。"""
        info = self.compose.container("redis")
        if self.state.data["run"].get("dumped") and info and info["Image"] != kept["redis"][1]:
            self.stack.restore_redis(self.dump)

    def finish_main(self) -> None:
        run = self.state.data["run"]
        self.drop_images(list(run["kept"]))
        self.dump.unlink(missing_ok=True)
        self.finish(f"更新に成功しました: {run['from'][:12]} -> {run['to'][:12]}",
                    deployed=run["to"], failed_commit=None, interrupted=None)

    def fail_main(self, reason: str, *, mark: bool = True) -> None:
        """元の版に戻す。mark なら、このコミットを再び試さない。"""
        run = self.state.data["run"]
        print("WARNING: 更新に失敗したため、元の版に戻します:", reason, flush=True)
        new = [image_id(name) for name, _ in run["kept"].values() if name.startswith(self.project.name)]
        self._restore_redis(run["kept"])
        self.repo.restore(run["from"], run["local"], advanced=run["advanced"])
        self.revert_images(run["kept"])
        result = "元の版に戻しました"
        try:
            services = self.compose.services()
            before = self.container_ids(services)
            changed = run["changed"]
            if changed is not None:   # 新しい版で消えたサービスも作り直す
                changed = [s for s in services if s in changed or not before[s]]
                if run.get("stopped"):
                    changed = sorted({*changed, "api", "dispatcher"})   # 写しを取るために止めたもの
            self._up(changed)
            self.restart_dependents(before)
            self.stack.wait_started([s for s in services if s not in run["broken"]], self.stack.web_ok)
        except DockerError as e:
            result = f"元の版に戻した後の起動を確かめられません ({e})"
        for image in new:   # 名前の無くなった、失敗した版。使っているものは Docker が拒む
            if image and image not in [old for _, old in run["kept"].values()]:
                docker("image", "rm", image, check=False)
        self.dump.unlink(missing_ok=True)
        self.finish(f"更新に失敗しました: {run['from'][:12]} -> {run['to'][:12]}: {reason}。{result}",
                    deployed=run["from"], **({"failed_commit": run["to"], "interrupted": None} if mark else {}))

    # 外部のイメージ

    def images(self) -> None:
        self.state.save(images_checked_at=time.time())
        services = self.compose.services()
        external = {s: v for s, v in services.items() if v[1]}
        wanted = {s: v for s, v in external.items() if is_running(self.compose.container(s))}
        together = {t: services[t] for s in wanted for t in TOGETHER.get(s, []) if t in services}
        kept = self.keep_images({**wanted, **together})
        self.state.save(run={"kind": "images", "kept": kept, "todo": []})
        failed = dict(self.state.data.get("failed_images", {}))
        items = []
        for service in wanted:
            new = self._pull(service, kept, failed)
            if new:
                items.append(service)
                self.state.step(todo=items)
        if items:
            self.stack.wait_idle(self.max_wait)
        results = []
        for service in items:
            new = image_id(kept[service][0])
            try:
                self._replace_one(service, kept)
            except DockerError as e:
                print(f"WARNING: {service} の更新に失敗したため、元に戻します:", e, flush=True)
                self._revert_one(service, kept)
                failed[service] = new
                results.append(f"{service} は失敗して元に戻しました ({e})")
            else:
                failed.pop(service, None)
                results.append(f"{service} を {kept[service][1][7:19]} から {new[7:19]} に更新しました")
            self.state.step(todo=self.state.data["run"]["todo"][1:], dumped=False)
            self.dump.unlink(missing_ok=True)
        self.drop_images(list(kept))
        self.finish("外部のイメージ: " + ("、".join(results) or "新しい版はありません"), failed_images=failed)

    def _pull(self, service: str, kept: dict[str, list[str]], failed: dict[str, str]) -> bool:
        """新版を取得する。入れ替えるべきなら True。"""
        name, old = kept[service]
        try:
            self.compose.run("pull", "--quiet", service)
            new = image_id(name)
            if new == old:
                return False
            if new == failed.get(service):
                print(f"INFO: {service} の新版は前に失敗したため、見送ります")
                self.revert_images({service: kept[service]})
                return False
            if TOGETHER.get(service):
                self.compose.run("build", "--pull", "--no-cache", *TOGETHER[service])
        except DockerError as e:
            print(f"WARNING: {service} の新版を用意できません:", e, flush=True)
            self.revert_images({s: kept[s] for s in [service, *TOGETHER.get(service, [])] if s in kept})
            return False
        return True

    def _replace_one(self, service: str, kept: dict[str, list[str]]) -> None:
        group = [s for s in [service, *TOGETHER.get(service, [])] if s in kept]
        connected = service != "cloudflare" or self.stack.tunnel_connected()
        before = self.container_ids(self.compose.services())
        counts = self._prepare_redis(self.compose.services()) if service == "redis" else None
        self.compose.run("up", "-d", "--no-build", "--no-deps", *group)
        if counts:   # 書き込む側を動かす前に比べる
            self.stack.wait_started(["redis"], lambda: self.stack.redis_kept(counts))
        self.restart_dependents(before)
        dependents = RESTART_AFTER.get(service, [])
        self.stack.wait_started(
            [*group, *dependents],
            lambda: (not connected or self.stack.service_ok(service)) and self.stack.web_ok())

    def _revert_one(self, service: str, kept: dict[str, list[str]]) -> None:
        group = {s: kept[s] for s in [service, *TOGETHER.get(service, [])] if s in kept}
        if service == "redis":
            self._restore_redis(kept)
        self.revert_images(group)
        before = self.container_ids(self.compose.services())
        try:
            self.compose.run("up", "-d", "--no-build", "--no-deps", *group, *RESTART_AFTER.get(service, []))
            self.restart_dependents(before)
            self.stack.wait_started([*group], self.stack.web_ok)
        except DockerError as e:
            print(f"ERROR: {service} を元に戻した後の起動を確かめられません:", e, flush=True)

    # 途中で止まった後

    def recover(self) -> None:
        run = self.state.data.get("run")
        if not run:
            return
        print("WARNING: 途中で止まった更新を片付けます", flush=True)
        if run["kind"] == "images":
            for service in run["todo"]:
                self._revert_one(service, run["kept"])
            # 用意しただけで入れ替えていないもの
            self.revert_images({s: v for s, v in run["kept"].items()
                                if (self.compose.container(s) or {}).get("Image") == v[1]})
            self.dump.unlink(missing_ok=True)
            self.finish("外部のイメージの更新が途中で止まったため、残りを元に戻しました")
            return
        if run.get("verified"):
            self.finish_main()
            return
        count = self.state.data.get("interrupted", {}).get(run["to"], 0) + 1
        self.state.save(interrupted={run["to"]: count})
        self.fail_main("途中で止まりました", mark=count >= MAX_INTERRUPTED)


def main() -> int:
    applier = None
    try:
        applier = Applier(Project.load(os.environ["SELF_UPDATE_PROJECT"]),
                          int(os.environ.get("SELF_UPDATE_MAX_WAIT") or 86400))
        command, *args = sys.argv[1:]
        {"main": applier.main, "images": applier.images, "recover": applier.recover}[command](*args)
    except (RepoError, DockerError, github.GithubError) as e:
        print("WARNING: 更新を見送りました:", e, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
