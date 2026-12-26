"""ログイン用ブラウザが Windows で使えるかを確かめるための exe。ダウンロードはしない。

操作画面をそのまま出し、サイトの一覧とログインの操作だけを動かす。
保存先は本番とは別のフォルダ(%LOCALAPPDATA%\\ytdlpServer-check)で、終わったら丸ごと消せる。
"""
from __future__ import annotations

import ipaddress
import os
import socket
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import urlsplit

DATA = Path(os.environ.get("YTDLP_DATA_DIR")
            or Path(os.environ["LOCALAPPDATA"]) / "ytdlpServer-check")
# 下で読み込むモジュールは、読み込んだ時点の環境変数を見る
os.environ["YTDLP_DATA_DIR"] = str(DATA)
os.environ["COOKIE_DIR"] = str(DATA / "cookies")
os.environ["TLDEXTRACT_CACHE"] = str(DATA / "cache")

import cookies  # noqa: E402
import main as login_app  # noqa: E402
from aiohttp import web  # noqa: E402
from session import SessionManager  # noqa: E402
from windows_browser import WindowsBrowser, find_browser, remove_leftovers  # noqa: E402

FROZEN_DIR = getattr(sys, "_MEIPASS", None)
WEB_DIR = (Path(FROZEN_DIR) / "web" if FROZEN_DIR
           else Path(__file__).resolve().parents[2] / "web" / "src")
SESSION_TIMEOUT = 1800   # ロックや画面が消えるのを待てるよう、本番(15 分)より長くする
EMPTY = {"options": "", "savedir": "", "namefield": ""}
Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


def is_lan(address: str | None) -> bool:
    try:
        return ipaddress.ip_address(address or "").is_private
    except ValueError:
        return False


def is_own_host(host: str) -> bool:
    """IP アドレスか、この PC の名前で呼ばれたか(名前の向き先のすり替えを防ぐ)。"""
    name = (urlsplit(f"//{host}").hostname or "").lower()
    return is_lan(name) or name in ("localhost", socket.gethostname().lower())


@web.middleware
async def lan_only(request: web.Request, handler: Handler) -> web.StreamResponse:
    """ログイン中の画面を操作できるため、LAN の外と、別のサイトのページからの要求を断る。"""
    origin = request.headers.get("Origin")
    changes = request.method not in ("GET", "HEAD") or "Upgrade" in request.headers
    if (not is_lan(request.remote) or not is_own_host(request.host)
            or (changes and origin
                and urlsplit(origin).netloc.lower() != request.host.lower())):
        return web.json_response({"message": "この接続元からは使えません。"}, status=403)
    return await handler(request)


async def index(_: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB_DIR / "index.html")


async def settings(_: web.Request) -> web.Response:
    sites = []
    for e in cookies.profile_entries():
        path = cookies.cookie_path(e["name"])
        saved = path.stat().st_mtime if path.is_file() else None
        sites.append({**e, **EMPTY, "login": "valid" if saved else "missing",
                      "updated_at": saved})
    return web.json_response({"default": EMPTY, "sites": sites})


async def jobs(_: web.Request) -> web.Response:
    return web.json_response({"jobs": [], "counts": {}, "ttl": 0})


async def schedule(_: web.Request) -> web.Response:
    return web.json_response([])


async def unavailable(_: web.Request) -> web.Response:
    return web.json_response(
        {"message": "確認用のため、ログイン以外は使えません。"}, status=400)


def create_app() -> web.Application:
    app = web.Application(middlewares=[lan_only])
    app.add_subapp("/login", login_app.create_app(
        SessionManager(WindowsBrowser, SESSION_TIMEOUT)))
    app.add_routes([
        web.get("/", index), web.get("/settings", settings),
        web.get("/jobs", jobs), web.get("/schedule", schedule),
        web.static("/", WEB_DIR),
        web.route("*", "/{path:.*}", unavailable)])
    return app


def listen(port: int) -> socket.socket:
    """待ち受けを始める。ほかのプロセスと同じポートを分け合わない。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    sock.bind(("0.0.0.0", port))  # noqa: S104
    return sock


def lan_addresses() -> list[str]:
    found = socket.gethostbyname_ex(socket.gethostname())[2]
    return [a for a in found if is_lan(a) and not a.startswith("127.")]


def run() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    port = int(os.environ.get("PORT", "8080"))
    try:
        sock = listen(port)
    except OSError as e:
        print(f"ERROR: ポート {port} を使えません: {e}")
        return 1
    # ポートを取れた = ほかに動いていない。前回の異常終了で残ったものを消す
    remove_leftovers()
    try:
        print("使うブラウザ:", find_browser(os.environ.get("BROWSER_PATH", "")))
    except RuntimeError as e:
        print("ERROR: Chrome も Edge も見つかりません:", e)
        return 1
    print("この PC で開く:        ", f"http://127.0.0.1:{port}/")
    for address in lan_addresses():
        print("スマートフォンで開く:  ", f"http://{address}:{port}/")
    print("保存先:", DATA)
    print("終わるときは、この窓で Ctrl+C を押してください。")
    web.run_app(create_app(), sock=sock, print=None, access_log=None)
    return 0


if __name__ == "__main__":
    sys.exit(run())
