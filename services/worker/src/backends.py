"""worker の起動先を抽象化する。

DockerBackend: docker-socket-proxy 経由で、dispatcher と同じイメージ・マウント・
ネットワークのコンテナを作成・起動する。
"""
from __future__ import annotations

import threading
import uuid
from collections import deque

WORKER_LABEL_KEY = "ytdlp.role"
WORKER_LABEL_VALUE = "worker"
WORKER_ID_LABEL_KEY = "ytdlp.worker_id"


class DockerBackend:
    """docker-socket-proxy 経由で worker コンテナを起動する (Docker Compose)。

    dispatcher 自身のコンテナ (`self_id`、既定でホスト名 = コンテナ ID) を inspect し、
    同じイメージ・マウント (`volumes_from`)・ネットワーク (`network_mode=container:`) で
    worker コンテナを作る。ジョブの内容 (URL・オプション) は読まない。
    """

    def __init__(self, docker_host: str, self_id: str, worker_command: list[str],
                 stop_timeout: int = 30) -> None:
        import docker  # noqa: PLC0415 (遅延 import)

        self._docker = docker
        self.client = docker.DockerClient(base_url=docker_host)
        self.self_id = self_id
        self.worker_command = worker_command
        self.stop_timeout = stop_timeout
        self.wake_event = threading.Event()
        self._lock = threading.Lock()
        self._recent_exits: deque[tuple[str, int]] = deque(maxlen=100)
        self._events_ok = True
        threading.Thread(target=self._watch_events, daemon=True).start()

    def _filters(self) -> dict:
        return {"label": [f"{WORKER_LABEL_KEY}={WORKER_LABEL_VALUE}"]}

    def _list_workers(self) -> list:
        return self.client.containers.list(filters=self._filters())

    def reconcile(self) -> int:
        return len(self._list_workers())

    def running_count(self) -> int:
        try:
            return len(self._list_workers())
        except Exception as e:  # noqa: BLE001
            print("WARNING: Failed to list worker containers:", e)
            return 0

    def start_worker(self) -> None:
        self_container = self.client.containers.get(self.self_id)
        # 画像 ID をそのまま使う (`.image` プロパティは IMAGES API を追加で要求する
        # ため使わない。proxy には CONTAINERS/POST/EVENTS しか許可していない)。
        image = self_container.attrs["Image"]
        worker_id = f"w-{uuid.uuid4().hex[:12]}"
        env = [*self_container.attrs.get("Config", {}).get("Env", []),
               f"WORKER_ID={worker_id}"]
        try:
            # stop_timeout は containers.run() の対応キーワードに無いため渡さない。
            # 停止時は stop_all() が毎回 timeout を明示して stop() を呼ぶ (自前で管理)。
            self.client.containers.run(
                image=image,
                command=self.worker_command,
                environment=env,
                volumes_from=[self.self_id],
                network_mode=f"container:{self.self_id}",
                labels={WORKER_LABEL_KEY: WORKER_LABEL_VALUE,
                        WORKER_ID_LABEL_KEY: worker_id},
                detach=True,
                auto_remove=True,
            )
        except Exception as e:  # noqa: BLE001
            print("ERROR: Failed to start worker container:", e)
            with self._lock:
                self._recent_exits.append((worker_id, 1))
            self.wake_event.set()

    def pop_recent_exits(self) -> list[tuple[str, int]]:
        with self._lock:
            exits = list(self._recent_exits)
            self._recent_exits.clear()
        return exits

    def stop_all(self, timeout: float) -> None:
        try:
            workers = self._list_workers()
        except Exception as e:  # noqa: BLE001
            print("WARNING: Failed to list worker containers for stop:", e)
            return
        for c in workers:
            try:
                c.stop(timeout=int(timeout))
            except Exception as e:  # noqa: BLE001
                print("WARNING: Failed to stop worker container", c.id, ":", e)

    def _watch_events(self) -> None:
        """worker コンテナの終了 (die) を検知して即時に起床する (best-effort)。

        docker-socket-proxy が EVENTS を許可していない・接続が切れた場合は諦めて
        定期スキャンでの発見に任せる (機能上は必須ではない)。
        """
        filters = {**self._filters(), "type": ["container"], "event": ["die"]}
        try:
            for event in self.client.events(decode=True, filters=filters):
                attrs = event.get("Actor", {}).get("Attributes", {})
                worker_id = attrs.get(WORKER_ID_LABEL_KEY, "")
                with self._lock:
                    try:
                        self._recent_exits.append((worker_id, int(attrs.get("exitCode", "0"))))
                    except ValueError:
                        self._recent_exits.append((worker_id, 1))
                self.wake_event.set()
        except Exception as e:  # noqa: BLE001
            self._events_ok = False
            print(
                "WARNING: Docker events stream unavailable "
                "(falling back to periodic scan only):", e)
