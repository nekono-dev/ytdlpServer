"""操作画面の E2E 用。画面のファイルを配信し、api の応答を偽のもので返す。

`/login/*` は、偽のブラウザをつないだ本物の制御 API (services/browser) が答える。
api の応答の形は、openspec の変更 add-web-ui の design.md (決定 5・7・8) に合わせる。
`/test/*` はテスト専用。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services/common"))

import fake_server
import site_modules
from aiohttp import web

ROOT = Path(__file__).resolve().parents[2]
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 18081
STATE: dict = {}
# services/api/src/site_settings.py の INITIAL と同じ内容 (test_api_web.py で確かめる)
INITIAL = {"options": "--format bv*+ba/best --merge-output-format mp4", "savedir": "", "namefield": "%(title)s [%(id)s]"}


def setting(options: str = "", savedir: str = "", namefield: str = "") -> dict:
    return {"options": options, "savedir": savedir, "namefield": namefield}


def reset() -> None:
    common = json.loads((ROOT / "services/common/presets.json").read_text(encoding="utf-8"))["presets"]
    STATE.clear()
    STATE.update(
        default=setting("--windows-filenames", "unsorted"),
        sites={p["name"]: {"name": p["name"], "label": p["label"], "domains": p["domains"], "preset": True,
                           "start_url": p["start_url"], "login": "missing", "updated_at": None, **setting()}
               for p in common},
        jobs=[], schedule=[], requests=[], history=[], push=[], relogin={}, setup={"platform": "docker"}, login_required=False, slow=False, ttl=30 * 86400)
    STATE["sites"]["youtube"].update(setting("-f bv*+ba/best --merge-output-format mp4", "youtube"))
    STATE["sites"]["niconico"].update(login="expired", savedir="niconico")


def job(status: str, title: str, url: str, **kw: object) -> dict:
    return {"id": f"{title}-{len(STATE['jobs'])}", "status": status, "title": title, "url": url, "savedir": "",
            "created_at": time.time(), "finished_at": None, "failed_count": 0, "error": "", "error_code": "",
            "auth_profile": "", "thumbnail": "", **kw}


def fail(message: str) -> web.Response:
    return web.json_response({"message": message}, status=400)


def bad_option(body: dict) -> str:
    return next((w for w in body.get("options", "").split() if w in ("--exec", "--cookies")), "")


def filled(s: dict) -> dict:
    standard = site_modules.STANDARD.get(s.get("name"))
    return {**s, **{k: s.get(k) or v for k, v in INITIAL.items()},
            "module": s.get("module") or standard, "standard_module": standard}


def read_module(body: dict, name: str = "") -> str:
    """送られたモジュールを、本物と同じ処理で読む。誤りなら理由を返す。"""
    try:
        module = site_modules.decode(body.pop("module", None))
    except ValueError as e:
        return str(e)
    if module and module != site_modules.STANDARD.get(name):
        body["module"] = module
    return ""


async def settings(_: web.Request) -> web.Response:
    return web.json_response({"initial": INITIAL, "default": filled(STATE["default"]),
                              "sites": [filled(s) for s in STATE["sites"].values()]})


async def put_default(request: web.Request) -> web.Response:
    body = await request.json()
    if bad_option(body):
        return fail(f"Option {bad_option(body)} is not allowed.")
    if reason := read_module(body):
        return fail(reason)
    STATE["default"] = body
    return web.json_response({})


async def put_site(request: web.Request) -> web.Response:
    name, body = request.match_info["name"], await request.json()
    if bad_option(body):
        return fail(f"Option {bad_option(body)} is not allowed.")
    if reason := read_module(body, name):
        return fail(reason)
    if name in STATE["sites"]:
        STATE["sites"][name].pop("module", None)
    base = STATE["sites"].setdefault(name, {"name": name, "label": name, "preset": False, "start_url": None,
                                            "login": "missing", "updated_at": None})
    base.update(body)
    return web.json_response({})


async def delete_site(request: web.Request) -> web.Response:
    found = STATE["sites"].pop(request.match_info["name"], None)
    return web.json_response({"message": "x"}, status=200 if found else 404)


async def jobs(_: web.Request) -> web.Response:
    counts: dict[str, int] = {}
    for j in STATE["jobs"]:
        counts[j["status"]] = counts.get(j["status"], 0) + 1
    return web.json_response({"jobs": STATE["jobs"], "counts": counts, "ttl": STATE["ttl"]})


async def push_key(_: web.Request) -> web.Response:
    return web.json_response({"key": "AAEC"})


async def push_history(_: web.Request) -> web.Response:
    return web.json_response({"items": STATE["history"]})


async def relogin_settings(_: web.Request) -> web.Response:
    return web.json_response({"sites": [
        {"name": s["name"], "label": s["label"],
         **STATE["relogin"].get(s["name"], {"enabled": True, "days_before": 3, "time": "09:00"})}
        for s in STATE["sites"].values()]})


async def put_relogin_setting(request: web.Request) -> web.Response:
    body = await request.json()
    STATE["relogin"][request.match_info["name"]] = body
    return web.json_response(body)


async def push_subscription(request: web.Request) -> web.Response:
    STATE["push"].append({"method": request.method, **await request.json()})
    return web.json_response({}, status=201 if request.method == "POST" else 200)


async def setup_info(_: web.Request) -> web.Response:
    return web.json_response(STATE["setup"])


async def delete_job(request: web.Request) -> web.Response:
    job_id = request.match_info["id"]
    STATE["requests"].append({"delete": job_id})
    found = next((j for j in STATE["jobs"] if j["id"] == job_id), None)
    if found is None:
        return web.json_response({"message": "No such job."}, status=404)
    if found["status"] not in ("completed", "failed"):
        return web.json_response({"message": "The job is not finished."}, status=409)
    STATE["jobs"].remove(found)
    return web.json_response({"message": "Removed."})


async def delete_completed(request: web.Request) -> web.Response:
    STATE["requests"].append({"delete_all": request.query.get("status")})
    count = sum(j["status"] == "completed" for j in STATE["jobs"])
    STATE["jobs"] = [j for j in STATE["jobs"] if j["status"] != "completed"]
    return web.json_response({"message": "Removed.", "count": count})


def accept(body: dict) -> dict:
    entry = job("probing", "", body["url"])
    entry["id"] = f"intake{len(STATE['jobs'])}"
    if STATE["login_required"]:
        name = next((s["name"] for s in STATE["sites"].values() if any(d in body["url"] for d in s["domains"])), "")
        entry.update(status="failed", error_code="login_required", auth_profile=name)
    STATE["jobs"].insert(0, entry)
    return entry


async def download(request: web.Request) -> web.Response:
    body = await request.json()
    STATE["requests"].append(body)
    if bad_option(body):
        return fail(f"Option {bad_option(body)} is not allowed.")
    return web.json_response({"id": accept(body)["id"]}, status=202)


async def retry(request: web.Request) -> web.Response:
    ids = (await request.json())["ids"]
    STATE["requests"].append({"retry": ids})
    for j in STATE["jobs"]:
        if j["id"] in ids:
            j.update(status="queued", error="", error_code="", failed_count=0)
    return web.json_response({"count": len(ids)})


async def schedule(request: web.Request) -> web.Response:
    if request.method == "GET":
        return web.json_response(STATE["schedule"])
    STATE["schedule"].append(await request.json())
    return web.json_response({})


async def scheduled(request: web.Request) -> web.Response:
    body = await request.json()
    STATE["requests"].append(body)
    n = len(STATE["schedule"]) if body["count"] == "all" else body["count"]
    for r in STATE["schedule"][:n]:
        accept(r)
    del STATE["schedule"][:n]
    return web.json_response({"count": n}, status=202)


async def test_state(request: web.Request) -> web.Response:
    """GET で中身を読み、POST で書き換える。空の POST は最初の状態に戻す。"""
    if request.method == "POST":
        body = await request.json()
        if not body:
            reset()
        for j in body.pop("jobs", []):
            STATE["jobs"].append(job(**j))
        STATE.update(body)
    return web.json_response(STATE)


@web.middleware
async def mark_login(request: web.Request, handler: object) -> web.StreamResponse:
    """cookie を保存したら、設定の一覧のログインの状態に反映する(本物では api が cookie から読む)。"""
    response = await handler(request)
    if request.path == "/login/session/commit" and response.status == 200:
        name = json.loads(response.body)["profile"]
        STATE["sites"][name].update(login="valid", updated_at=time.time())
    return response


async def index(_: web.Request) -> web.FileResponse:
    return web.FileResponse(ROOT / "services/web/src/index.html")


def main() -> None:
    reset()
    app = web.Application(middlewares=[mark_login])
    app.add_subapp("/login", fake_server.create_fake_app())
    app.add_routes([
        web.get("/", index), web.get("/settings", settings), web.put("/settings/default", put_default),
        web.put("/settings/sites/{name}", put_site), web.delete("/settings/sites/{name}", delete_site),
        web.get("/jobs", jobs), web.delete("/jobs", delete_completed), web.delete("/jobs/{id:.+}", delete_job),
        web.post("/download", download), web.post("/download/retry", retry),
        web.post("/download/scheduled", scheduled), web.get("/schedule", schedule), web.post("/schedule", schedule),
        web.get("/setup/info", setup_info), web.get("/push/key", push_key), web.get("/push/history", push_history),
        web.get("/push/relogin-settings", relogin_settings),
        web.put("/push/relogin-settings/{name}", put_relogin_setting),
        web.post("/push/subscriptions", push_subscription), web.delete("/push/subscriptions", push_subscription),
        web.get("/test/state", test_state), web.post("/test/state", test_state),
        web.static("/", ROOT / "services/web/src")])
    web.run_app(app, host="127.0.0.1", port=PORT, print=None)


if __name__ == "__main__":
    main()
