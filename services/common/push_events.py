"""通知する出来事を、保存先の列に積む。送るのは api の 1 つのスレッド (services/api/src/push.py)。

暗号の部品を使わないので、worker と dispatcher からも読み込める。積めなくても、呼び出し側は続ける。
"""
from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from redis import Redis

KEY = "ytdlp:push:events"
MAX_AGE = 24 * 60 * 60   # 送れないものを捨てるまでの秒数


def add(client: Redis, kind: str, title: str, url: str) -> None:
    """kind は completed・failed・login。title が無ければ URL を示す。"""
    try:
        client.rpush(KEY, json.dumps({"kind": kind, "text": title or url, "at": time.time()}, ensure_ascii=False))
        client.expire(KEY, MAX_AGE)   # 送る側が動いていなくても、たまり続けないようにする
    except Exception as e:  # noqa: BLE001 (通知の失敗は、ダウンロードの結果に影響させない)
        print("WARNING: failed to queue a notification:", e)


def add_for_job(client: Redis, kind: str, key: str) -> None:
    """ジョブの記録から題名と URL を読んで積む。"""
    try:
        data = client.hgetall(key) or {}
    except Exception as e:  # noqa: BLE001
        print("WARNING: failed to queue a notification:", e)
        return
    job_id = key.split(":")[-1]
    title = data.get("output_name") or data.get("filename") or ""
    add(client, kind, "" if title == job_id else title, data.get("url") or job_id)
