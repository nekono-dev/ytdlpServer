"""通知する出来事を、保存先の列に積む。送るのは api の 1 つのスレッド (services/api/src/push.py)。

暗号の部品を使わないので、worker と dispatcher からも読み込める。積めなくても、呼び出し側は続ける。
"""
from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

import cookies

if TYPE_CHECKING:
    from redis import Redis

KEY = "ytdlp:push:events"
MAX_AGE = 24 * 60 * 60   # 送れないものを捨てるまでの秒数
HISTORY_KEY = "ytdlp:push:history"   # 通知の履歴。状況の記録とは別で、記録を消しても残る
HISTORY_AGE = 30 * 24 * 60 * 60


def add(client: Redis, kind: str, title: str, url: str, *,
        profile: str | None = None, texts: dict[str, str] | None = None) -> None:
    """kind は completed・failed・login・relogin。title が無ければ URL を示す。

    profile があれば、通知と履歴を押すとそのサイトの設定を開く。
    texts は言語ごとの本文 (ja・en)。無ければ title を使う。
    """
    try:
        event = json.dumps({"kind": kind, "text": title or url, "at": time.time(),
                            **({"profile": profile} if profile else {}),
                            **({"texts": texts} if texts else {})}, ensure_ascii=False)
        client.rpush(HISTORY_KEY, event)
        client.expire(HISTORY_KEY, HISTORY_AGE)
        _trim(client)
        client.rpush(KEY, event)
        client.expire(KEY, MAX_AGE)   # 送る側が動いていなくても、たまり続けないようにする
    except Exception as e:  # noqa: BLE001 (通知の失敗は、ダウンロードの結果に影響させない)
        print("WARNING: failed to queue a notification:", e)


def _trim(client: Redis) -> None:
    """古い履歴を先頭から捨てる。"""
    while (raw := client.lpop(HISTORY_KEY)) is not None:
        if time.time() - json.loads(raw)["at"] <= HISTORY_AGE:
            client.lpush(HISTORY_KEY, raw)
            return


def history(client: Redis) -> list[dict]:
    """通知の履歴。新しい順。"""
    oldest = time.time() - HISTORY_AGE
    events = [json.loads(raw) for raw in client.lrange(HISTORY_KEY, 0, -1)]
    return [{"kind": e["kind"], "title": e["text"], "at": int(e["at"]),
             **({"profile": e["profile"]} if e.get("profile") else {})}
            for e in reversed(events) if e["at"] >= oldest]


def site_label(profile: str | None) -> str:
    entry = cookies.find_entry(profile) if profile else None
    return entry["label"] if entry else (profile or "")


def add_login(client: Redis, title: str, url: str, profile: str | None) -> None:
    """ログインが必要な失敗を知らせる。サイト名を入れ、同じログインでは 1 度だけにする。"""
    if profile and not cookies.claim_failure_notice(profile):
        return
    label = site_label(profile)
    text = f"{label}: {title or url}" if label else (title or url)
    add(client, "login", text, url, profile=profile)


def add_for_job(client: Redis, kind: str, key: str) -> None:
    """ジョブの記録から題名と URL を読んで積む。"""
    try:
        data = client.hgetall(key) or {}
    except Exception as e:  # noqa: BLE001
        print("WARNING: failed to queue a notification:", e)
        return
    job_id = key.split(":")[-1]
    title = data.get("output_name") or data.get("filename") or ""
    title = "" if title == job_id else title
    if kind == "login":
        profile = data.get("auth_profile") or cookies.resolve_profile(data.get("url"))
        add_login(client, title, data.get("url") or job_id, profile)
        return
    add(client, kind, title, data.get("url") or job_id)
