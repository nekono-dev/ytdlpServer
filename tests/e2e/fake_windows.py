"""操作画面の E2E 用。Windows 版の入口と本物の API に、偽のブラウザと、解析を始めない受け付けをつなぐ。

記録は LocalStore、設定と cookie は一時フォルダに保存する。`/test/state` は fake_web.py と同じ使い方のテスト専用。
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fake_server
from aiohttp import web
from helpers import ROOT, FakeRedis, load_service

sys.path.insert(0, str(ROOT / "services/windows/src"))
import gateway

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 18084
COOKIES = tempfile.mkdtemp(prefix="cookies-")
STORE = FakeRedis()
LOGIN = fake_server.create_fake_app(COOKIES)
API = load_service("api", COOKIES, STORE)
STATE: dict = {}


class Intakes:
    """依頼を解析せず、解析中のままにする。ログインが要る状態なら、1 回目はその理由の失敗、2 回目は成功にする。"""

    def submit(self, _: object, intake_id: str) -> None:
        if not STATE["login_required"]:
            return
        url = STORE.hget(API.intakes.key_of(intake_id), "url")
        if intake_id in STATE["refused"]:
            API.intakes.finish(STORE, intake_id, "ytdlp:queue", [json.dumps(
                {"id": "retried", "url": url, "options": [], "savedir": "", "filename": "f", "created_at": time.time()})])
            return
        STATE["refused"].append(intake_id)
        API.intakes.fail(STORE, intake_id, "ERROR: login required", "login_required", API.cookies.resolve_profile(url))


class Ids:
    """受け付けの番号を、テストで分かるものにする。"""

    def uuid4(self) -> SimpleNamespace:
        STATE["added"] += 1
        return SimpleNamespace(hex=f"intake{STATE['added'] - 1}")


def reset() -> None:
    STATE.clear()
    STATE.update(requests=[], refused=[], login_required=False, added=0, ttl=30 * 86400)
    for key in list(STORE.scan_iter(match="*")):
        STORE.delete(key)
    for path in Path(COOKIES).glob("*"):
        path.unlink()
    API.site_settings.save_default({"options": "--windows-filenames", "savedir": "unsorted", "namefield": ""})
    data = API.site_settings._load()
    data["sites"] = {"youtube": {"options": "-f bv*+ba/best --merge-output-format mp4", "savedir": "youtube",
                                 "namefield": "", "domains": ["youtube.com", "youtu.be"]},
                     "niconico": {"options": "", "savedir": "niconico", "namefield": "",
                                  "domains": ["nicovideo.jp", "nico.ms"]}}
    API.site_settings._save(data)
    API.cookies.save_profile("niconico", b"# Netscape HTTP Cookie File\n")
    API.cookies.mark_expired(STORE, "niconico")


def add_job(status: str, title: str, url: str, **extra: object) -> None:
    job_id = f"{title}-{STATE['added']}"
    now = str(time.time() - STATE["added"])   # 一覧は新しい順。渡した順に並べる
    STATE["added"] += 1
    if status == "queued":
        STORE.rpush("ytdlp:queue", json.dumps(
            {"id": job_id, "url": url, "options": [], "savedir": "", "filename": title, "created_at": now}))
        return
    error = str(extra.pop("error", ""))
    if "progress" in extra:
        extra["progress"] = json.dumps(extra["progress"]) if extra["progress"] else ""
    STORE.hset(f"ytdlp:jobs:{status}:{job_id}", mapping={
        "status": status, "url": url, "filename": title, "created_at": now, "completed_at": now, "failed_at": now,
        "failed_count": "1", "error": f"ERROR: {error}", **{k: str(v) for k, v in extra.items()}})


async def test_state(request: web.Request) -> web.Response:
    if request.method == "POST":
        body = await request.json()
        if not body:
            reset()
        for j in body.pop("jobs", []):
            add_job(**j)
        if "sites" in body:
            data = API.site_settings._load()
            data["sites"] = {k: {f: s[f] for f in ("options", "savedir", "namefield", "domains")}
                             for k, s in body.pop("sites").items()}
            API.site_settings._save(data)
        STATE.update(body)
        API.intakes.TTL = STATE["ttl"]
    raw = API.site_settings._load()["sites"]
    saved = API.site_settings.list_all(STORE)
    return web.json_response({**STATE, "default": saved["default"], "sites": {s["name"]: {**s, **raw.get(s["name"], {})} for s in saved["sites"]}})


@web.middleware
async def record(request: web.Request, handler: object) -> web.StreamResponse:
    if request.path == "/test/state":
        return await test_state(request)
    if request.path.startswith("/download"):
        body = await request.json()
        STATE["requests"].append({"retry": body["ids"]} if request.path == "/download/retry" else body)
    elif request.method == "DELETE" and request.path.startswith("/jobs"):
        STATE["requests"].append({"delete": request.path.removeprefix("/jobs/")} if request.path != "/jobs"
                                 else {"delete_all": request.query.get("status")})
    return await handler(request)


def main() -> None:
    API.EXECUTOR = Intakes()
    API.intakes.uuid = Ids()
    API.THUMBNAILS.path = lambda _, url: url   # 動画サイトから取得せず、渡したものをそのまま示す
    reset()
    app = gateway.create_app(API.app, LOGIN, ROOT / "services/web/src")
    app.middlewares.append(record)
    web.run_app(app, host="127.0.0.1", port=PORT, print=None, access_log=None)


if __name__ == "__main__":
    main()
