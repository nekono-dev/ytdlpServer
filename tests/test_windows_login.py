"""ログイン用ブラウザの確認用の exe を、本物の Edge か Chrome で動かす。Windows だけで動く。

CHECK_EXE に exe のパスがあればそれを、無ければソースのまま動かす。
CHECK_BROWSER にブラウザのパスがあればそれを使う(無ければ Edge)。
CHECK_LOCKED があれば、PC の画面をロックしてから確かめる。
CHECK_APP があれば、CHECK_EXE は確認用ではなく本番のアプリ(ytdlp-server.exe)とみなす。
"""
import asyncio
import ctypes
import importlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import aiohttp
from aiohttp import web

ROOT = Path(__file__).resolve().parent.parent
APP = bool(os.environ.get("CHECK_APP"))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = """<!DOCTYPE html><meta charset="utf-8"><body style="margin:0;height:4000px;background:#0a0">
<input id="i" style="position:absolute;left:0;top:0;width:300px;height:100px">
<script>onclick = (e) => fetch('/typed?v=click-' + e.pointerType);
fetch('/seen?webdriver=' + navigator.webdriver + '&ua=' + encodeURIComponent(navigator.userAgent));
onscroll = () => fetch('/typed?v=scrolled');
i.oninput = () => fetch('/typed?v=' + encodeURIComponent(i.value));</script>"""


def setUpModule() -> None:
    if sys.platform != "win32" or not os.environ.get("CHECK_LOCKED"):
        return
    user32 = ctypes.WinDLL("user32")
    user32.OpenInputDesktop.restype = ctypes.c_void_p
    user32.LockWorkStation()
    for _ in range(50):
        if not user32.OpenInputDesktop(0, False, 1):   # ロック中は開けない
            return
        time.sleep(0.2)
    raise RuntimeError("画面をロックできない")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def processes_using(text: str) -> list[str]:
    """コマンドラインに text を含むプロセス(ブラウザの残りを探す)。"""
    script = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'msedge.exe','chrome.exe'"
              " -and $_.CommandLine -like ('*' + $env:FIND + '*') } | ForEach-Object { $_.ProcessId }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script], text=True, check=True,
                         capture_output=True, env={**os.environ, "FIND": text}).stdout
    return out.split()


@unittest.skipUnless(sys.platform == "win32", "Windows だけで動く")
class WindowsLoginTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.typed: list[str] = []
        self.data = Path(tempfile.mkdtemp(prefix="login-check-"))
        self.url = f"http://127.0.0.1:{(port := free_port())}"
        exe = os.environ.get("CHECK_EXE")
        paths = [str(ROOT / "services" / p) for p in ("windows/src", "browser/src", "common")]
        self.cmd = [exe] if exe else [sys.executable, str(ROOT / "services/windows/src/login_check.py")]
        self.env = {**os.environ, "PORT": str(port), "YTDLP_DATA_DIR": str(self.data),
                    "BROWSER_PATH": os.environ.get("CHECK_BROWSER", EDGE),
                    "PYTHONPATH": os.pathsep.join(paths)}
        if APP:
            self.env["YTDLP_NO_OPEN"] = "1"
            self.env["YTDLP_APP_DIR"] = str(self.data)   # 配布するフォルダに、設定を残さない
            browser = self.env["BROWSER_PATH"]
            (self.data / "config.toml").write_text(   # yt-dlp は使わないため、ある exe なら何でもよい
                f"yt_dlp = '{browser}'\ndownload_dir = '{self.data}'\nport = {port}\nbrowser = '{browser}'\n",
                encoding="utf-8")
        self.http = aiohttp.ClientSession()
        self.addAsyncCleanup(self.http.close)

        async def page(_: web.Request) -> web.Response:
            response = web.Response(text=PAGE, content_type="text/html")
            response.set_cookie("user_session", "SECRET", httponly=True)
            return response

        async def typed(request: web.Request) -> web.Response:
            self.typed.append(request.query["v"])
            return web.Response()

        async def seen(request: web.Request) -> web.Response:
            self.seen = dict(request.query)
            return web.Response()
        site = web.Application()
        site.add_routes([web.get("/", page), web.get("/typed", typed), web.get("/seen", seen)])
        runner = web.AppRunner(site)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        self.site_port = free_port()
        await web.TCPSite(runner, "127.0.0.1", self.site_port).start()
        await self.launch()

    async def launch(self) -> None:
        self.app = subprocess.Popen(self.cmd, env=self.env)
        self.addCleanup(self.app.kill)
        for _ in range(100):
            try:
                await self.call("GET", "/login/session")
            except aiohttp.ClientError:
                await asyncio.sleep(0.2)
            else:
                return
        self.fail("アプリが起動しない")

    async def call(self, method: str, path: str, body: dict | None = None,
                   **headers: str) -> tuple[int, dict]:
        async with self.http.request(method, self.url + path, json=body, headers=headers) as r:
            return r.status, await r.json()

    async def until(self, condition: object, message: str, timeout: float = 20) -> None:
        end = time.monotonic() + timeout
        while not condition():
            if time.monotonic() > end:
                self.fail(message)
            await asyncio.sleep(0.2)

    async def start(self, *, mobile: bool) -> aiohttp.ClientWebSocketResponse:
        status, body = await self.call("POST", "/login/session", {
            "profile": "local", "start_url": f"http://127.0.0.1:{self.site_port}/", "mobile": mobile})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["state"], "running")
        ws = await self.http.ws_connect(self.url + "/login/ws")
        self.addAsyncCleanup(ws.close)
        self.frames: list[bytes] = []

        async def receive() -> None:
            async for m in ws:
                if m.type == aiohttp.WSMsgType.BINARY:
                    self.frames.append(m.data)
        task = asyncio.create_task(receive())
        self.addCleanup(task.cancel)
        await ws.send_str(json.dumps({"type": "viewport", "width": 400, "height": 600, "dpr": 1}))
        await self.until(lambda: self.frames, "画面が届かない")
        self.assertTrue(self.frames[0].startswith(b"\xff\xd8"))   # JPEG
        return ws

    async def assert_clean(self) -> None:
        for _ in range(25):
            if not processes_using(str(self.data)):
                break
            await asyncio.sleep(0.2)
        self.assertEqual(processes_using(str(self.data)), [])

    async def login(self, *, mobile: bool) -> None:
        ws = await self.start(mobile=mobile)
        await asyncio.sleep(1)
        before = len(self.frames)
        if mobile:
            point = [{"id": 1, "x": 50, "y": 50}]
            await ws.send_str(json.dumps({"type": "touch", "phase": "start", "points": point}))
            await ws.send_str(json.dumps({"type": "touch", "phase": "end", "points": []}))
        else:
            for phase in ("down", "up"):
                await ws.send_str(json.dumps({"type": "mouse", "phase": phase, "x": 50, "y": 50}))
        await asyncio.sleep(0.5)
        for text in ("Abc-1", "日本語"):
            await ws.send_str(json.dumps({"type": "text", "text": text}))
        await self.until(lambda: "Abc-1日本語" in self.typed, f"文字が届かない: {self.typed}")
        await self.until(lambda: len(self.frames) > before, "入力の後の画面が届かない")
        if mobile:   # 指での操作で、ページを送れること
            for phase, y in (("start", 500), *(("move", y) for y in range(480, 180, -30)), ("end", None)):
                points = [{"id": 1, "x": 200, "y": y}] if y else []
                await ws.send_str(json.dumps({"type": "touch", "phase": phase, "points": points}))
                await asyncio.sleep(0.02)
            await self.until(lambda: "scrolled" in self.typed, "スクロールできない")
        # タッチの無い PC でタッチが届くと、人の確認(Cloudflare)に受け付けられない
        self.assertIn("click-mouse", self.typed)
        self.assertNotIn("click-touch", self.typed)
        # 自動操作や、PC と食い違う端末とみなされると、サイトにログインを断られる
        self.assertEqual(self.seen["webdriver"], "false")
        self.assertIn("Windows NT", self.seen["ua"])
        self.assertNotIn("Mobile", self.seen["ua"])
        self.assertTrue(processes_using(str(self.data)))   # 探し方が合っていること

        status, body = await self.call("POST", "/login/session/commit")
        self.assertEqual((status, body["saved"]), (200, 1), body)
        saved = (self.data / "cookies/local.txt").read_bytes()
        self.assertIn(b"\tuser_session\tSECRET\n", saved)
        self.assertNotIn(b"\r", saved)
        record = (self.data / ("logs/ytdlp-server.log" if APP else "diagnostic.log")).read_text(encoding="utf-8")
        if not APP:
            self.assertIn(f"locked: {bool(os.environ.get('CHECK_LOCKED'))}", record)
        for secret in ("Abc-1", "日本語", "SECRET", "typed?"):
            self.assertNotIn(secret, record)
        await self.assert_clean()
        self.assertEqual(list((self.data / "browser-tmp").iterdir()), [])

    async def test_login_from_phone(self) -> None:
        await self.login(mobile=True)

    async def test_login_from_pc(self) -> None:
        await self.login(mobile=False)

    async def test_usual_browser_is_not_touched(self) -> None:
        """普段のブラウザを開いたままログインしても、その窓とデータはそのまま残る。"""
        usual = Path(tempfile.mkdtemp(prefix="usual-"))
        browser = subprocess.Popen([self.env["BROWSER_PATH"], f"--user-data-dir={usual}", "--no-first-run",
                                    f"http://127.0.0.1:{self.site_port}/"])
        self.addCleanup(subprocess.run, ["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)
        await self.until(lambda: hasattr(self, "seen"), "普段のブラウザが開かない")
        await self.start(mobile=False)
        status, body = await self.call("POST", "/login/session/commit")
        self.assertEqual((status, body["saved"]), (200, 1), body)
        await self.assert_clean()
        self.assertIsNone(browser.poll())
        self.assertIn(str(browser.pid), processes_using(str(usual)))
        self.assertTrue(list(usual.iterdir()))

    async def test_cancel(self) -> None:
        await self.start(mobile=True)
        self.assertEqual((await self.call("DELETE", "/login/session"))[0], 200)
        await self.assert_clean()
        self.assertEqual(list((self.data / "browser-tmp").iterdir()), [])
        self.assertFalse((self.data / "cookies/local.txt").exists())

    async def test_crash_leaves_nothing(self) -> None:
        await self.start(mobile=True)
        self.app.kill()
        self.app.wait()
        await self.assert_clean()
        self.assertTrue(list((self.data / "browser-tmp").iterdir()))   # データは残る
        await self.launch()
        self.assertFalse((self.data / "browser-tmp").exists())         # 次の起動で消える

    @unittest.skipIf(APP, "確認用の exe だけの表示。本番のものは test_windows_app.py で確かめる")
    async def test_second_start_tells_why(self) -> None:
        """古い exe が動いたまま新しい exe を開いても、気づけること。"""
        second = await asyncio.to_thread(
            subprocess.run, self.cmd, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=60)
        self.assertEqual(second.returncode, 1)
        self.assertIn("その窓を閉じてから", second.stdout.decode("utf-8"))
        self.assertEqual((await self.call("GET", "/login/session"))[0], 200)   # 前のものは動いたまま

    async def test_page_and_guard(self) -> None:
        async with self.http.get(self.url + "/") as r:
            self.assertIn("app.js", await r.text())
        async with self.http.get(self.url + "/app.js") as r:
            self.assertIn("javascript", r.content_type)
        status, body = await self.call("GET", "/settings")
        self.assertEqual((status, body["sites"][0]["name"]), (200, "youtube"))
        self.assertEqual(set(body), {"initial", "default", "sites"}, "操作画面が使う項目")
        for headers in ({"Origin": "http://evil.example"}, {"Host": "evil.example"}):
            self.assertEqual((await self.call("DELETE", "/login/session", **headers))[0], 403, headers)
        with self.assertRaises(aiohttp.WSServerHandshakeError):
            await self.http.ws_connect(self.url + "/login/ws", headers={"Origin": "http://evil.example"})


@unittest.skipUnless(sys.platform == "win32", "Windows だけで動く")
class BrowserChoiceTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.data = Path(tempfile.mkdtemp())
        paths = [str(ROOT / "services" / p) for p in ("windows/src", "browser/src", "common")]
        names = ("windows_browser", "session", "browser", "cookies", "netscape")
        for patch in (mock.patch.object(sys, "path", [*paths, *sys.path]),
                      mock.patch.dict(sys.modules), mock.patch.dict(os.environ, {
                          "YTDLP_DATA_DIR": str(self.data), "COOKIE_DIR": str(self.data), "BROWSER_PATH": ""})):
            patch.start()
            self.addCleanup(patch.stop)
        for name in names:
            sys.modules.pop(name, None)
        self.w = importlib.import_module("windows_browser")
        self.session = importlib.import_module("session")

    def test_configured_browser_comes_first(self) -> None:
        mine = self.data / "mine.exe"
        mine.write_text("")
        self.assertEqual(self.w.find_browser(str(mine)), str(mine))
        with self.assertRaises(self.w.BrowserNotFoundError):
            self.w.find_browser(str(self.data / "none.exe"))   # 書いた場所に無ければ、ほかを使わない

    def test_chrome_comes_before_edge(self) -> None:
        with mock.patch.object(self.w, "_registered", lambda exe: exe):
            self.assertEqual(self.w.find_browser(), "chrome.exe")
        with mock.patch.object(self.w, "_registered", lambda exe: exe if exe == "msedge.exe" else None), \
                mock.patch.dict(os.environ, {v: "" for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")}):
            self.assertEqual(self.w.find_browser(), "msedge.exe")

    async def test_reason_is_shown_when_no_browser_is_found(self) -> None:
        manager = self.session.SessionManager(self.w.WindowsBrowser)
        with mock.patch.object(self.w, "BROWSERS", ()), self.assertRaises(self.session.SessionError) as e:
            await manager.start("youtube")
        self.assertIn("設定ファイルの browser", e.exception.message)
        self.assertEqual(manager.state, "idle")
        self.assertEqual(list((self.data / "browser-tmp").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
