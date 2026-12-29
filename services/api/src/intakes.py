"""受け付けの記録。解析を待たずに応答した依頼 ("async": true) を、解析が終わるまで Redis に残す。

キー:
  ytdlp:intakes:<id>  hash  status は probing (解析中・解析待ち) / failed。解析に成功すると消え、ジョブに変わる
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from typing import TYPE_CHECKING

import push_events

if TYPE_CHECKING:
    from redis import Redis
    from redis.client import Pipeline

PREFIX = "ytdlp:intakes"
TTL = int(os.environ.get("REDIS_TTL", str(30 * 24 * 60 * 60)))  # ジョブの記録 (worker) と同じ設定を使う
INTERRUPTED = "ERROR: 解析の途中でサーバが再起動しました。"

# 状態の確認と変更の間に、別の要求が割り込まないようにする (書くのは api のプロセスだけ)
_lock = threading.Lock()


def key_of(intake_id: str) -> str:
    return f"{PREFIX}:{intake_id}"


def add(target: Redis | Pipeline, request: dict) -> str:
    """依頼の内容を記録して id を返す。target には、まとめて実行するための pipeline も渡せる。"""
    intake_id = uuid.uuid4().hex
    key = key_of(intake_id)
    target.hset(key, mapping={
        "status": "probing",
        "url": request["url"],
        "options": json.dumps(request.get("options") or [], ensure_ascii=False),
        "savedir": request.get("savedir") or "",
        "namefield": request.get("namefield") or "",
        "auth_profile": request.get("auth_profile") or "",
        # 空なら指定なし。実行するときの標準のモジュールを使う
        "module": json.dumps(request["module"], ensure_ascii=False) if request.get("module") else "",
        "created_at": str(time.time()),
        "error": "", "error_code": "", "login_profile": "",
    })
    target.expire(key, TTL)
    return intake_id


def load(client: Redis, intake_id: str) -> dict | None:
    data = client.hgetall(key_of(intake_id))
    if not data:
        return None
    return {
        "url": data["url"],
        "options": json.loads(data["options"]),
        "savedir": data["savedir"] or None,
        "namefield": data["namefield"] or None,
        "auth_profile": data["auth_profile"] or None,
        "module": json.loads(data.get("module") or "null"),  # 前の版の記録には無い
        "created_at": float(data["created_at"]),
    }


def finish(client: Redis, intake_id: str, queue_key: str, entries: list[str]) -> None:
    """記録を消してジョブを積む。片方だけが行われて、消えたり二重に積まれたりしないよう 1 回で行う。"""
    pipe = client.pipeline(transaction=True)
    pipe.delete(key_of(intake_id))
    pipe.rpush(queue_key, *entries)
    pipe.execute()


def fail(client: Redis, intake_id: str, error: str,
         error_code: str = "", login_profile: str | None = None) -> None:
    key = key_of(intake_id)
    pipe = client.pipeline(transaction=True)
    pipe.hset(key, mapping={
        "status": "failed", "error": error, "error_code": error_code,
        "login_profile": login_profile or "", "failed_at": str(time.time())})
    pipe.expire(key, TTL)
    pipe.execute()
    url = client.hget(key, "url") or ""
    if error_code == "login_required":
        push_events.add_login(client, "", url, login_profile)
    else:
        push_events.add(client, "failed", "", url)


def failed_ids(client: Redis) -> list[str]:
    return [k.removeprefix(f"{PREFIX}:") for k in client.scan_iter(match=f"{PREFIX}:*", count=200)
            if client.hget(k, "status") == "failed"]


def restart(client: Redis, intake_id: str) -> bool:
    """失敗した記録を、もう一度解析する状態に戻す。失敗した記録でなければ False。"""
    key = key_of(intake_id)
    with _lock:
        if client.hget(key, "status") != "failed":
            return False
        client.hset(key, mapping={
            "status": "probing", "error": "", "error_code": "", "login_profile": ""})
        client.expire(key, TTL)
    return True


def remove(client: Redis, intake_id: str) -> bool | None:
    """失敗した記録を消す。解析中なら消さずに False、記録が無ければ None。"""
    key = key_of(intake_id)
    with _lock:
        status = client.hget(key, "status")
        if status is None:
            return None
        return status == "failed" and bool(client.delete(key))


def recover(client: Redis) -> int:
    """前回の停止で解析が途切れた記録を、失敗にする (api の起動時に呼ぶ)。"""
    n = 0
    for key in client.scan_iter(match=f"{PREFIX}:*", count=200):
        if client.hget(key, "status") == "probing":
            fail(client, key.removeprefix(f"{PREFIX}:"), INTERRUPTED, "interrupted")
            n += 1
    return n
