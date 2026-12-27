"""依頼の状況の一覧 (GET /jobs) と、終わった記録の削除 (DELETE /jobs)。

一覧は、受け付けの記録・キュー・ジョブの記録を 1 つにまとめる。"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from typing import TYPE_CHECKING

import cookies
import intakes

if TYPE_CHECKING:
    from collections.abc import Callable

    from redis import Redis

QUEUE_KEY = "ytdlp:queue"
PROCESSING_PREFIX = "ytdlp:processing"
JOBS_PREFIX = "ytdlp:jobs"
NAMES_PREFIX = "ytdlp:names"
COMPLETED_LIMIT = 100
ERROR_LENGTH = 300
BATCH = 500
FIELDS = ("status", "url", "options", "savedir", "filename", "output_name", "created_at", "completed_at",
          "failed_at", "failed_count", "error", "error_code", "auth_profile", "login_profile",
          "thumbnail", "progress")
# 値に認証情報を含みうるオプション。エラーの文に現れたら伏せる
SECRET_OPTIONS = ("--video-password", "--proxy", "--add-headers")
RANK = {"in_progress": 0, "probing": 1, "queued": 2, "failed": 3, "completed": 4}
# 完了の記録の削除と、積み直し (再実行) が重ならないようにする (どちらも api のプロセスだけが行う)
_lock = threading.Lock()


def _secrets(options: list) -> list[str]:
    found = []
    for i, token in enumerate(options):
        name, eq, value = str(token).partition("=")
        if name in SECRET_OPTIONS:
            found.append(value if eq else str(options[i + 1]) if i + 1 < len(options) else "")
    # --add-headers は「名前:値」の形。値だけが現れることもある
    return [s for v in found for s in (v, v.partition(":")[2]) if s]


def brief_error(text: str, options: list) -> str:
    """yt-dlp の出力のうち、ERROR: の行だけを短くして返す。"""
    # 解析の失敗では、1 行目の前に「yt-dlp probe failed (rc=1): 」が付く
    lines = [m[1].strip() for m in re.finditer(r"(?:^|\(rc=-?\d+\): )ERROR:(.*)$", text or "", re.MULTILINE)]
    result = " ".join(dict.fromkeys(lines))
    result = re.sub(r"//[^/\s@]+@", "//***@", result)
    for secret in _secrets(options):
        result = result.replace(secret, "***")
    return result if len(result) <= ERROR_LENGTH else result[:ERROR_LENGTH] + "…"


def _number(value: object) -> float | None:
    try:
        return float(value) or None
    except (TypeError, ValueError):
        return None


def _progress(value: object) -> dict | None:
    try:
        parsed = json.loads(value or "null")
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _options(value: object) -> list:
    if isinstance(value, str):
        try:
            value = json.loads(value or "[]")
        except ValueError:
            return []
    return value if isinstance(value, list) else []


def _records(client: Redis, prefix: str) -> list[tuple[str, dict]]:
    """prefix で始まる hash を (id, 必要な項目) で返す。往復を減らすため、まとめて読む。"""
    keys = list(client.scan_iter(match=f"{prefix}:*", count=BATCH))
    result = []
    for i in range(0, len(keys), BATCH):
        pipe = client.pipeline(transaction=False)
        for key in keys[i:i + BATCH]:
            pipe.hmget(key, FIELDS)
        for key, values in zip(keys[i:i + BATCH], pipe.execute(), strict=True):
            data = dict(zip(FIELDS, values, strict=True))
            if data["status"]:  # 一覧を作る間に消えた記録は除く
                result.append((key.rpartition(":")[2], data))
    return result


def _waiting(client: Redis) -> list[tuple[str, dict]]:
    """キューのジョブと、取り出された直後のジョブ。"""
    raw = list(client.lrange(QUEUE_KEY, 0, -1))
    for key in client.scan_iter(match=f"{PROCESSING_PREFIX}:*", count=BATCH):
        raw += client.lrange(key, 0, -1)
    result = []
    for text in raw:
        try:
            job = json.loads(text)
            result.append((str(job["id"]), {**job, "status": "queued"}))
        except (ValueError, KeyError, TypeError):
            continue  # 読めないジョブは worker が退避する
    return result


def _job_status(d: dict, logged_in: Callable[[str], bool]) -> str:
    """ジョブの記録を、画面に出す状態に直す。"""
    if d["status"] == "failed" and not int(_number(d.get("failed_count")) or 0) and (
            d.get("error_code") != "login_required" or (d.get("auth_profile") and logged_in(d["auth_profile"]))):
        return "queued"  # 再試行を指示した直後や、停止による中断。すぐに再び実行される
    return d["status"]


def list_jobs(client: Redis) -> dict:
    """新しい順の一覧と、状態ごとの件数。完了は新しい COMPLETED_LIMIT 件だけ (件数は全体)。"""
    logins: dict[str, bool] = {}

    def logged_in(profile: str) -> bool:
        if profile not in logins:
            logins[profile] = cookies.profile_state(client, profile) == "valid"
        return logins[profile]

    # 状態が進む向き (受け付け → キュー → ジョブ) に読む。逆だと、読む間に進んだものが一覧から抜ける
    accepted = dict(_records(client, intakes.PREFIX))
    found = accepted | dict(_waiting(client)) | dict(_records(client, JOBS_PREFIX))
    jobs = []
    for job_id, d in found.items():
        status = d["status"] if job_id in accepted else _job_status(d, logged_in)
        code = d.get("error_code") or ""
        profile = d.get("login_profile") or d.get("auth_profile") or ""
        failed_count = int(_number(d.get("failed_count")) or 0)
        if code == "login_required" and not profile:
            profile = cookies.resolve_profile(d.get("url")) or ""
        failed = status == "failed"
        jobs.append({
            "id": job_id,
            "status": status,
            "title": d.get("output_name") or d.get("filename") or "",
            "url": d.get("url") or "",
            "savedir": d.get("savedir") or "",
            "created_at": _number(d.get("created_at")),
            "finished_at": _number(d.get("completed_at") if status == "completed" else d.get("failed_at"))
            if failed or status == "completed" else None,
            "failed_count": failed_count,
            "error": brief_error(d.get("error") or "", _options(d.get("options"))) if failed else "",
            "error_code": code if failed else "",
            "auth_profile": profile,
            "thumbnail": d.get("thumbnail") or "",
            "progress": _progress(d.get("progress")) if status == "in_progress" else None,
        })
    counts = Counter(j["status"] for j in jobs)
    completed = sorted((j for j in jobs if j["status"] == "completed"), key=lambda j: -(j["finished_at"] or 0))
    dropped = {j["id"] for j in completed[COMPLETED_LIMIT:]}
    # 同じ時刻のもの (1 つのプレイリスト) は、実行中を先にし、あとはキューの順のままにする
    jobs = sorted((j for j in jobs if j["id"] not in dropped),
                  key=lambda j: (-(j["created_at"] or 0), RANK.get(j["status"], 9)))
    return {"jobs": jobs, "counts": dict(counts), "ttl": intakes.TTL}


def _release_names(client: Redis, job_ids: set[str]) -> None:
    """消したジョブのファイル名の予約を解く。残すと、同じ動画を送り直したときに番号が付く。"""
    try:
        keys = list(client.scan_iter(match=f"{NAMES_PREFIX}:*", count=BATCH))
        for i in range(0, len(keys), BATCH):
            pipe = client.pipeline(transaction=False)
            for key in keys[i:i + BATCH]:
                pipe.get(key)
            mine = [k for k, owner in zip(keys[i:i + BATCH], pipe.execute(), strict=True) if owner in job_ids]
            if mine:
                client.delete(*mine)
    except Exception as e:
        print("WARNING: failed to release output names:", e)  # 記録は消えている。予約は期限で消える


def requeue_completed(client: Redis, job_id: str) -> bool:
    """完了の記録を、同じ内容のジョブとしてキューへ積み直す。完了の記録が無ければ False。

    保存先の同じ名前のファイルは、取得に成功してから置き換える (overwrite)。
    """
    key = f"{JOBS_PREFIX}:completed:{job_id}"
    with _lock:
        data = client.hgetall(key)
        if not data:
            return False
        job = {name: data.get(name, "") for name in (
            "url", "savedir", "filename", "auth_profile", "module_url", "thumbnail", "output_name")}
        job |= {"id": job_id, "options": _options(data.get("options")),
                "module": json.loads(data.get("module") or "null"),  # 前の版の記録には無い
                "overwrite": True, "created_at": time.time()}
        pipe = client.pipeline(transaction=True)
        pipe.delete(key)
        pipe.rpush(QUEUE_KEY, json.dumps(job, ensure_ascii=False))
        pipe.execute()
    return True


def remove(client: Redis, job_id: str) -> bool | None:
    """完了か失敗の記録を消す。終わっていなければ消さずに False、記録が無ければ None。"""
    with _lock:
        return _remove(client, job_id)


def _remove(client: Redis, job_id: str) -> bool | None:
    removed = intakes.remove(client, job_id)
    if removed is not None:
        return removed
    # 状態が進む向きに確かめる。移る途中で前後の記録が両方あるときは、終わっていないとみなす
    if any(i == job_id for i, _ in _waiting(client)) or client.exists(f"{JOBS_PREFIX}:in_progress:{job_id}"):
        return False
    for status in ("failed", "completed"):
        key = f"{JOBS_PREFIX}:{status}:{job_id}"
        data = dict(zip(FIELDS, client.hmget(key, FIELDS), strict=True))
        if not data["status"]:
            continue
        if _job_status(data, lambda p: cookies.profile_state(client, p) == "valid") != status:
            return False
        # worker は RENAMENX で取り出す。どちらか一方だけが成功するので、実行中の記録は消えない
        if not client.delete(key):
            return False
        _release_names(client, {job_id})
        return True
    return None


def remove_completed(client: Redis) -> int:
    """完了の記録をすべて消し、件数を返す。一覧に出ない古いものも含む。"""
    keys = list(client.scan_iter(match=f"{JOBS_PREFIX}:completed:*", count=BATCH))
    count = sum(client.delete(*keys[i:i + BATCH]) for i in range(0, len(keys), BATCH))
    if count:
        _release_names(client, {k.removeprefix(f"{JOBS_PREFIX}:completed:") for k in keys})
    return count
