"""ログイン用ブラウザが Windows で使えるかを確かめるための exe。ダウンロードはしない。

操作画面をそのまま出し、サイトの一覧とログインの操作だけを動かす。
保存先は本番とは別のフォルダ(%LOCALAPPDATA%\\ytdlpServer-check)で、終わったら丸ごと消せる。
"""
from __future__ import annotations

import asyncio
import contextlib
import ctypes
import ipaddress
import json
import os
import socket
import sys
import time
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
import login_app  # noqa: E402
from aiohttp import web  # noqa: E402
from session import SessionManager  # noqa: E402
from windows_browser import WindowsBrowser, find_browser, remove_leftovers  # noqa: E402

FROZEN_DIR = getattr(sys, "_MEIPASS", None)
WEB_DIR = (Path(FROZEN_DIR) / "web" if FROZEN_DIR
           else Path(__file__).resolve().parents[2] / "web" / "src")
SESSION_TIMEOUT = 1800   # ロックや画面が消えるのを待てるよう、本番(15 分)より長くする
LOG = DATA / "diagnostic.log"
PAGE_STATE = ("JSON.stringify([document.readyState, document.visibilityState, "
              "document.body ? document.body.innerText.length : -1, innerWidth, innerHeight, navigator.webdriver])")
# services/api/src/site_settings.py の INITIAL と同じ内容 (test_api_web.py で確かめる)
INITIAL = {"options": "--format bv*+ba/best --merge-output-format mp4", "savedir": "", "namefield": "%(title)s [%(id)s]"}
Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


def log(*parts: object) -> None:
    """調査用の記録。入力した文字・cookie・URL の ? 以降は書かない。"""
    line = " ".join([time.strftime("%H:%M:%S"), *map(str, parts)])
    print(line)
    with contextlib.suppress(OSError), LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def short(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}{p.path}"[:150]


def is_locked() -> bool:
    """画面がロックされているか(操作中のデスクトップを開けない)。"""
    user32 = ctypes.WinDLL("user32")
    user32.OpenInputDesktop.restype = ctypes.c_void_p
    user32.CloseDesktop.argtypes = (ctypes.c_void_p,)
    desktop = user32.OpenInputDesktop(0, False, 1)  # noqa: FBT003
    if desktop:
        user32.CloseDesktop(desktop)
    return not desktop


class LoggedBrowser(WindowsBrowser):
    """どこで止まったかを記録する。

    Runtime.enable は、サイトの人の確認に見つかることがあるため使わない。
    """

    def __init__(self, *, mobile: bool) -> None:
        super().__init__(mobile=mobile)
        self.from_phone = mobile
        self.frames = 0
        self.waiting: dict[str, tuple[float, str]] = {}   # 返事を待っている通信
        self.watcher: asyncio.Task | None = None

    async def start(self, start_url: str) -> None:
        log("---- start", short(start_url), "from phone:", self.from_phone, "locked:", is_locked())
        self.watcher = asyncio.create_task(self._watch())
        await super().start(start_url)
        log("started")

    async def stop(self) -> None:
        if self.watcher:
            self.watcher.cancel()
        log("---- stop  frames:", self.frames)
        await super().stop()

    async def _setup(self, sid: str) -> None:
        await super()._setup(sid)
        await self.send("Network.enable", {}, sid)

    async def send(self, method: str, params: dict | None = None,
                   session_id: str | None = None) -> dict:
        began = time.monotonic()
        try:
            result = await super().send(method, params, session_id)
        except Exception as e:
            log("NG", method, f"{time.monotonic() - began:.1f}s", repr(e))
            raise
        if time.monotonic() - began > 1:
            log("slow", method, f"{time.monotonic() - began:.1f}s")
        return result

    async def _event(self, ev: dict) -> None:
        method, p = ev.get("method"), ev.get("params", {})
        if method == "Page.screencastFrame":
            self.frames += 1
        elif method == "Network.requestWillBeSent":
            self.waiting[p["requestId"]] = (time.monotonic(), short(p["request"]["url"]))
        elif method == "Network.loadingFinished":
            self.waiting.pop(p["requestId"], None)
        elif method == "Network.loadingFailed":
            _, url = self.waiting.pop(p["requestId"], (0, "?"))
            log("load failed:", p.get("errorText"), p.get("blockedReason", ""), url)
        elif method == "Network.responseReceived" and p["response"]["status"] >= 400:  # noqa: PLR2004
            log("status", p["response"]["status"], short(p["response"]["url"]))
        elif method in ("Inspector.targetCrashed", "Target.targetCrashed"):
            log("page crashed")
        await super()._event(ev)

    async def _watch(self) -> None:
        """始めの 1 分だけ、5 秒ごとにページの様子を記録する。"""
        for _ in range(12):
            await asyncio.sleep(5)
            state: object = "not connected"
            if self.session_id:
                with contextlib.suppress(Exception):
                    r = await self.send("Runtime.evaluate", {
                        "expression": PAGE_STATE, "returnByValue": True}, self.session_id)
                    state = json.loads(r["result"]["value"])
            late = [u for t, u in self.waiting.values() if time.monotonic() - t > 4]  # noqa: PLR2004
            log("page:", state, short(self.url), "frames:", self.frames,
                "locked:", is_locked(), "waiting:", late[:5])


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
    response = await handler(request)
    if not response.prepared:   # 新しい exe に替えたとき、前の画面のファイルと混ざらないようにする
        response.headers["Cache-Control"] = "no-cache"
    return response


async def index(_: web.Request) -> web.FileResponse:
    return web.FileResponse(WEB_DIR / "index.html")


async def settings(_: web.Request) -> web.Response:
    sites = []
    for e in cookies.profile_entries():
        path = cookies.cookie_path(e["name"])
        saved = path.stat().st_mtime if path.is_file() else None
        sites.append({**e, **INITIAL, "login": "valid" if saved else "missing",
                      "updated_at": saved})
    return web.json_response({"initial": INITIAL, "default": INITIAL, "sites": sites})


async def jobs(_: web.Request) -> web.Response:
    return web.json_response({"jobs": [], "counts": {}, "ttl": 0})


async def schedule(_: web.Request) -> web.Response:
    return web.json_response([])


async def unavailable(_: web.Request) -> web.Response:
    return web.json_response(
        {"message": "確認用のため、ログイン以外は使えません。"}, status=400)


def ignore_reset(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    """相手が接続を切っただけのときに出る、Windows の asyncio の無害なエラーを出さない。"""
    if not isinstance(context.get("exception"), ConnectionResetError):
        loop.default_exception_handler(context)


async def quiet(_: web.Application) -> None:
    asyncio.get_running_loop().set_exception_handler(ignore_reset)


def create_app() -> web.Application:
    app = web.Application(middlewares=[lan_only])
    app.add_subapp("/login", login_app.create_app(
        SessionManager(LoggedBrowser, SESSION_TIMEOUT)))
    app.add_routes([
        web.get("/", index), web.get("/settings", settings),
        web.get("/jobs", jobs), web.get("/schedule", schedule),
        web.static("/", WEB_DIR),
        web.route("*", "/{path:.*}", unavailable)])
    app.on_startup.append(quiet)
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
        print("前に開いた login-check が動いたままなら、その窓を閉じてから、もう一度開いてください。")
        return 1
    # ポートを取れた = ほかに動いていない。前回の異常終了で残ったものを消す
    remove_leftovers()
    DATA.mkdir(parents=True, exist_ok=True)
    LOG.unlink(missing_ok=True)
    try:
        print("使うブラウザ:", find_browser(os.environ.get("BROWSER_PATH", "")))
    except RuntimeError as e:
        print("ERROR: Chrome も Edge も見つかりません:", e)
        return 1
    print("動かしている exe:", sys.executable)
    print("この PC で開く:        ", f"http://127.0.0.1:{port}/")
    for address in lan_addresses():
        print("スマートフォンで開く:  ", f"http://{address}:{port}/")
    print("保存先:", DATA)
    print("調査用の記録:", LOG)
    print("終わるときは、この窓で Ctrl+C を押してください。")
    web.run_app(create_app(), sock=sock, print=None, access_log=None)
    return 0


if __name__ == "__main__":
    code = run()
    if code and FROZEN_DIR and sys.stdin and sys.stdin.isatty():
        input("Enter キーを押すと閉じます。")   # exe を開いたときは、理由を読む前に窓が消えるため
    sys.exit(code)
