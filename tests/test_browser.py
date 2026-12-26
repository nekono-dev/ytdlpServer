import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiohttp.test_utils import TestClient, TestServer
from helpers import is_private, load_service


def ck(domain: str, name: str = "n", value: str = "v", **kw: object) -> dict:
    return {"domain": domain, "name": name, "value": value, "path": "/", "secure": True,
            "httpOnly": False, "session": False, "expires": 1900000000.5, **kw}


class FakeBrowser:
    """ChromiumBrowser の代わり。起動・cookie・入力を記録する。"""

    instances: list["FakeBrowser"] = []
    cookies: list[dict] = []
    fail_start = False
    fail_get = False

    def __init__(self, *, mobile: bool) -> None:
        self.mobile = mobile
        self.clients: set = set()
        self.url = ""
        self.started: list[str] = []
        self.stopped = 0
        self.inputs: list[dict] = []
        FakeBrowser.instances.append(self)

    async def start(self, start_url: str) -> None:
        if FakeBrowser.fail_start:
            raise RuntimeError("boom")
        self.started.append(start_url)

    async def get_cookies(self) -> list[dict]:
        if FakeBrowser.fail_get:
            raise RuntimeError("cdp down")
        return FakeBrowser.cookies

    async def stop(self) -> None:
        self.stopped += 1

    async def handle_input(self, m: dict, client: object) -> None:
        self.inputs.append(m)
        if m.get("type") == "probe":
            await client.send_str(json.dumps({"type": "probe", "seq": m.get("seq"), "editable": True}))


def reset_fake() -> None:
    FakeBrowser.instances = []
    FakeBrowser.cookies = [ck(".nicovideo.jp", "user_session", "TOPSECRETVALUE", httpOnly=True),
                           ck(".google.com", "SID", "OTHER")]
    FakeBrowser.fail_start = FakeBrowser.fail_get = False


class NetscapeTest(unittest.TestCase):
    def setUp(self) -> None:
        load_service("browser", tempfile.mkdtemp())
        self.n = sys.modules["netscape"]

    def test_site_domain(self) -> None:
        for url, want in (("https://account.nicovideo.jp/login", "nicovideo.jp"),
                          ("https://www.example.co.jp/", "example.co.jp"),
                          ("http://127.0.0.1:8099/login", "127.0.0.1"),
                          ("http://localhost:3000/", "localhost")):
            self.assertEqual(self.n.site_domain(url), want, url)

    def test_filter_keeps_only_site(self) -> None:
        cs = [ck(".nicovideo.jp", "a"), ck("www.nicovideo.jp", "b"), ck("nicovideo.jp", "c"),
              ck(".google.com", "d"), ck("accounts.google.com", "e"),
              ck("evilnicovideo.jp", "f"), ck(".jp", "g"), ck("127.0.0.1", "h")]
        kept = self.n.filter_cookies(cs, ["nicovideo.jp"])
        self.assertEqual([c["name"] for c in kept], ["a", "b", "c"])
        both = self.n.filter_cookies(cs, ["nicovideo.jp", "google.com"])
        self.assertEqual([c["name"] for c in both], ["a", "b", "c", "d", "e"])
        self.assertEqual(self.n.filter_cookies(cs, []), [])

    def test_filter_public_suffix_not_kept(self) -> None:
        kept = self.n.filter_cookies([ck(".co.jp", "a"), ck(".example.co.jp", "b")],
                                     [self.n.site_domain("https://www.example.co.jp/")])
        self.assertEqual([c["name"] for c in kept], ["b"])

    def test_to_netscape(self) -> None:
        text = self.n.to_netscape([
            ck(".nicovideo.jp", "plain", "1", secure=False),
            ck("www.nicovideo.jp", "sess", "2", session=True, expires=-1),
            ck(".nicovideo.jp", "user_session", "3", httpOnly=True)])
        rows = [ln.split("\t") for ln in text.splitlines()[1:]]
        self.assertEqual(text.splitlines()[0], "# Netscape HTTP Cookie File")
        self.assertEqual(rows[0], [".nicovideo.jp", "TRUE", "/", "FALSE", "1900000000", "plain", "1"])
        self.assertEqual(rows[1], ["www.nicovideo.jp", "FALSE", "/", "TRUE", "0", "sess", "2"])
        self.assertEqual(rows[2][0], "#HttpOnly_.nicovideo.jp")


class InputTest(unittest.TestCase):
    """操作画面の入力 → CDP 呼び出しの変換。"""

    def setUp(self) -> None:
        load_service("browser", tempfile.mkdtemp())
        self.conv = sys.modules["browser"].input_to_cdp

    def test_touch(self) -> None:
        start = self.conv({"type": "touch", "phase": "start", "points": [{"id": 3, "x": "1.5", "y": 2}]})
        self.assertEqual(start, [("Input.dispatchTouchEvent",
                                  {"type": "touchStart", "touchPoints": [{"x": 1.5, "y": 2.0, "id": 3}]})])
        end = self.conv({"type": "touch", "phase": "end", "points": [{"x": 1, "y": 2}]})
        self.assertEqual(end[0][1], {"type": "touchEnd", "touchPoints": []})
        self.assertEqual(self.conv({"type": "touch", "phase": "move", "points": []}), [])
        many = self.conv({"type": "touch", "phase": "move", "points": [{"x": i, "y": i} for i in range(9)]})
        self.assertEqual(len(many[0][1]["touchPoints"]), 5)

    def test_mouse(self) -> None:
        down = self.conv({"type": "mouse", "phase": "down", "x": 1, "y": 2})[0][1]
        self.assertEqual((down["type"], down["button"], down["clickCount"]), ("mousePressed", "left", 1))
        drag = self.conv({"type": "mouse", "phase": "move", "x": 1, "y": 2, "pressed": True})[0][1]
        self.assertEqual((drag["type"], drag["buttons"]), ("mouseMoved", 1))
        hover = self.conv({"type": "mouse", "phase": "move", "x": 1, "y": 2})[0][1]
        self.assertEqual((hover["button"], hover["buttons"]), ("none", 0))

    def test_keys_and_text(self) -> None:
        enter = self.conv({"type": "key", "key": "Enter"})
        self.assertEqual([c[1]["type"] for c in enter], ["keyDown", "keyUp"])
        self.assertEqual(enter[0][1]["text"], "\r")
        self.assertNotIn("text", enter[1][1])
        self.assertEqual(self.conv({"type": "key", "key": "F12"}), [])
        # 日本語・絵文字・改行を含む文字は insertText。長い貼り付けも insertText
        self.assertEqual(self.conv({"type": "text", "text": "日本語"}),
                         [("Input.insertText", {"text": "日本語"})])
        for t in ("a日", "a\nb", "😀", "x" * 65):
            self.assertEqual(self.conv({"type": "text", "text": t})[0][0], "Input.insertText", t)
        self.assertEqual(self.conv({"type": "text", "text": ""}), [])
        self.assertEqual(self.conv({"type": "text", "text": 5}), [])

    def test_ascii_text_uses_key_events(self) -> None:
        calls = self.conv({"type": "text", "text": "Ab1_ @"})
        types = [c[0] if c[0] == "pause" else c[1]["type"] for c in calls]
        self.assertEqual(types, ["keyDown", "keyUp", "pause"] * 5 + ["keyDown", "keyUp"])
        self.assertNotIn("Input.insertText", [c[0] for c in calls])
        downs = [c[1] for c in calls if c[0] != "pause" and c[1]["type"] == "keyDown"]
        self.assertEqual([d["text"] for d in downs], list("Ab1_ @"))
        upper, lower, digit, underscore, space, at = downs
        self.assertEqual((upper["code"], upper["modifiers"], upper["windowsVirtualKeyCode"]), ("KeyA", 8, 65))
        self.assertEqual((lower["code"], lower["modifiers"]), ("KeyB", 0))
        self.assertEqual((digit["code"], digit["windowsVirtualKeyCode"]), ("Digit1", 49))
        self.assertEqual((underscore["code"], underscore["modifiers"]), ("Minus", 8))
        self.assertEqual((space["code"], space["windowsVirtualKeyCode"]), ("Space", 32))
        self.assertEqual(at["modifiers"], 8)
        # keyUp には text を付けない
        ups = [c[1] for c in calls if c[0] != "pause" and c[1]["type"] == "keyUp"]
        self.assertTrue(all("text" not in u for u in ups))
        # 1 文字なら pause は入らない
        self.assertEqual([c[0] for c in self.conv({"type": "text", "text": "a"})], ["Input.dispatchKeyEvent"] * 2)

    def test_probe_and_nav_and_invalid(self) -> None:
        probe = self.conv({"type": "probe", "x": 10, "y": 20})
        self.assertEqual(probe[0][0], "probe")
        self.assertTrue(probe[0][1].endswith("(10.0, 20.0)"))
        # 座標は数値に変換されるため、式への文字列の注入はできない
        self.assertEqual(self.conv({"type": "probe", "x": "1);alert(1", "y": 0}), [])
        self.assertEqual(self.conv({"type": "nav", "action": "back"})[0][1], {"expression": "history.back()"})
        self.assertEqual(self.conv({"type": "nav", "action": "reload"}), [("Page.reload", {})])
        for bad in ({"type": "touch", "phase": "x"}, {"type": "mouse", "phase": "down"}, {"type": "zzz"}, {}):
            self.assertEqual(self.conv(bad), [], bad)


class LaunchTest(unittest.TestCase):
    def setUp(self) -> None:
        load_service("browser", tempfile.mkdtemp())
        self.b = sys.modules["browser"]

    def test_chromium_args(self) -> None:
        args = self.b.chromium_args("/tmp/p", mobile=False, lang="ja,en-US,en")
        self.assertIn("--accept-lang=ja,en-US,en", args)
        self.assertIn("--user-data-dir=/tmp/p", args)
        # ヘッドレスにしない・GPU を無効にしない(WebGL を使えるようにする)
        for bad in ("--headless", "--headless=new", "--disable-gpu"):
            self.assertNotIn(bad, args)
        for flag in self.b.WEBGL_FLAGS:
            self.assertIn(flag, args)
        self.assertFalse([a for a in args if a.startswith("--user-agent")])
        self.assertEqual((args[0], args[-1]), ("chromium", "about:blank"))

    def test_cdp_port_is_loopback_only(self) -> None:
        args = self.b.chromium_args("/tmp/p", mobile=False)
        self.assertIn("--remote-debugging-port=9222", args)
        self.assertFalse([a for a in args if a.startswith("--remote-debugging-address")])

    def test_mobile_ua_only_when_mobile(self) -> None:
        args = self.b.chromium_args("/tmp/p", mobile=True)
        ua = [a for a in args if a.startswith("--user-agent=")]
        self.assertEqual(len(ua), 1)
        self.assertIn("Mobile Safari", ua[0])
        self.assertIn(f"--accept-lang={self.b.DEFAULT_LANG}", args)

    def test_utc_warning(self) -> None:
        import contextlib
        import io
        import os
        for tz, warned in (("Asia/Tokyo", False), ("UTC", True), ("", True)):
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"TZ": tz}), contextlib.redirect_stdout(out):
                self.b.warn_if_utc()
            self.assertEqual("WARNING" in out.getvalue(), warned, tz)
        out = io.StringIO()
        env = {k: v for k, v in os.environ.items() if k != "TZ"}
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out):
            self.b.warn_if_utc()
        self.assertIn("WARNING", out.getvalue(), "TZ 未設定は UTC 扱い")


class TabsTest(unittest.IsolatedAsyncioTestCase):
    """ChromiumBrowser のタブの追従・表示領域・フレームの応答(CDP は差し替える)。"""

    async def asyncSetUp(self) -> None:
        import shutil
        load_service("browser", tempfile.mkdtemp())
        self.b = sys.modules["browser"].ChromiumBrowser(mobile=True)
        self.addCleanup(shutil.rmtree, self.b.profile_dir, True)
        self.calls: list[tuple] = []
        self.pages = [{"targetId": "t1", "type": "page"}]

        async def send(method: str, params: dict | None = None, session_id: str | None = None) -> dict:
            self.calls.append((method, params, session_id))
            if method == "Target.attachToTarget":
                return {"sessionId": "s-" + params["targetId"]}
            if method == "Target.getTargets":
                return {"targetInfos": self.pages}
            if method == "Target.getTargetInfo":
                return {"targetInfo": {"url": "https://x/"}}
            return {}

        self.b.send = send

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]

    async def test_popup_tab_is_followed(self) -> None:
        await self.b._event({"method": "Target.targetCreated", "params": {
            "targetInfo": {"targetId": "t2", "type": "page", "openerId": "t1"}}})
        self.assertEqual(self.b.target_id, "t2")
        self.assertIn("Target.activateTarget", self.names())
        await self.b._event({"method": "Target.targetCreated", "params": {
            "targetInfo": {"targetId": "t3", "type": "page"}}})
        self.assertEqual(self.b.target_id, "t2", "元のタブを持たないタブには追従しない")

    async def test_closed_tab_falls_back_to_remaining(self) -> None:
        await self.b.switch("t1")
        await self.b.switch("t2")
        self.pages = [{"targetId": "t1", "type": "page"}]
        await self.b._on_destroyed("t2")
        self.assertEqual(self.b.target_id, "t1")

    async def test_viewport_applies_to_all_tabs_and_is_clamped(self) -> None:
        await self.b.switch("t1")
        await self.b.switch("t2")
        self.calls.clear()
        await self.b.set_viewport(5000, 100, 9)
        self.assertEqual(self.b.viewport, {"width": 2000, "height": 240, "dpr": 2.0})
        metrics = [c for c in self.calls if c[0] == "Emulation.setDeviceMetricsOverride"]
        self.assertEqual(sorted(c[2] for c in metrics), ["s-t1", "s-t2"])
        self.assertTrue(all(c[1]["mobile"] for c in metrics))
        cast = [c for c in self.calls if c[0] == "Page.startScreencast"]
        self.assertEqual(cast[-1][1]["maxWidth"], 4000)

    async def test_screencast_frame_is_forwarded_and_acked(self) -> None:
        import base64

        class Client:
            def __init__(self) -> None:
                self.sent: list[bytes] = []

            async def send_bytes(self, payload: bytes) -> None:
                self.sent.append(payload)

        await self.b.switch("t1")
        client = Client()
        self.b.clients.add(client)
        self.calls.clear()
        await self.b._event({"method": "Page.screencastFrame", "sessionId": "s-t1", "params": {
            "data": base64.b64encode(b"JPEG").decode(), "sessionId": 7}})
        self.assertEqual(client.sent, [b"JPEG"])
        self.assertEqual(self.calls[-1][:2], ("Page.screencastFrameAck", {"sessionId": 7}))

    async def test_screencast_timeout_is_not_repeated(self) -> None:
        """1 回に 15 秒かかるため、答えないときは繰り返さず、読み込みの完了時に任せる。"""
        await self.b.switch("t1")
        original = self.b.send

        async def send(method: str, *a: object) -> dict:
            await original(method, *a)
            if method == "Page.startScreencast":
                raise sys.modules["browser"].CdpTimeoutError(method)
            return {}
        self.b.send = send
        self.calls.clear()
        await self.b._start_screencast()
        self.assertEqual(self.names(), ["Page.startScreencast"])
        self.assertFalse(self.b._casting)


class NoReplyTest(unittest.IsolatedAsyncioTestCase):
    """ブラウザが答えないとき。"""

    async def asyncSetUp(self) -> None:
        import shutil
        load_service("browser", tempfile.mkdtemp())
        self.m = sys.modules["browser"]
        self.m.CALL_TIMEOUT = 0.05
        self.b = self.m.ChromiumBrowser(mobile=True)
        self.addCleanup(shutil.rmtree, self.b.profile_dir, True)
        self.silent = "Page.navigate"
        test = self

        class Ws:
            async def send_str(self, text: str) -> None:
                call = json.loads(text)
                if call["method"] != test.silent:
                    result = {"targetInfos": [{"targetId": "t1", "type": "page"}], "sessionId": "s",
                              "targetInfo": {}}
                    test.b.pending[call["id"]].set_result({"result": result})

            async def close(self) -> None:
                pass

            def __aiter__(self) -> "Ws":
                return self

            async def __anext__(self) -> None:
                raise StopAsyncIteration

        async def connect(*_: object, **__: object) -> Ws:
            return Ws()

        class Reply:
            async def __aenter__(self) -> "Reply":
                return self

            async def __aexit__(self, *_: object) -> None:
                pass

            async def json(self) -> dict:
                return {"webSocketDebuggerUrl": "ws://x"}

        async def launch() -> None:
            pass
        self.b._launch = launch
        http = mock.Mock(get=lambda _: Reply(), ws_connect=connect)
        http.close = mock.AsyncMock()
        patcher = mock.patch.object(self.m.aiohttp, "ClientSession", return_value=http)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_slow_site_does_not_fail_the_start(self) -> None:
        await self.b.start("https://slow.example/")
        self.assertEqual(self.b.session_id, "s")

    async def test_other_calls_fail_with_their_name(self) -> None:
        self.silent = "Target.attachToTarget"
        with self.assertRaisesRegex(RuntimeError, "Target.attachToTarget: no reply"):
            await self.b.start("https://x.example/")


class SessionTest(unittest.IsolatedAsyncioTestCase):
    URL = "https://account.nicovideo.jp/login"

    def setUp(self) -> None:
        self.dir = tempfile.mkdtemp()
        load_service("browser", self.dir)
        self.s = sys.modules["session"]
        reset_fake()
        self.mgr = self.s.SessionManager(FakeBrowser, timeout=3600)

    async def asyncTearDown(self) -> None:
        await self.mgr.cancel()

    def store(self) -> Path:
        return Path(self.dir) / "nico.txt"

    async def test_start_validation(self) -> None:
        for profile, url in (("../x", self.URL), ("", self.URL), (None, self.URL), ("a", "ftp://x/"),
                             ("a", "javascript:alert(1)"), ("a", ""), ("a", None), ("a", "http://")):
            with self.assertRaises(self.s.SessionError, msg=(profile, url)) as cm:
                await self.mgr.start(profile, url)
            self.assertEqual(cm.exception.status, 400)
        self.assertEqual((self.mgr.state, FakeBrowser.instances), ("idle", []))

    async def test_preset_uses_definition(self) -> None:
        FakeBrowser.cookies = [ck(".youtube.com", "SAPISID"), ck(".google.com", "SID"),
                               ck("accounts.google.com", "LSID"), ck(".doubleclick.net", "IDE")]
        await self.mgr.start("youtube", "https://ignored.example/")
        self.assertTrue(FakeBrowser.instances[0].started[0].startswith("https://accounts.google.com/"))
        res = await self.mgr.commit()
        self.assertEqual((res["saved"], res["domains"]), (3, ["youtube.com", "youtu.be", "google.com"]))
        text = (Path(self.dir) / "youtube.txt").read_text()
        self.assertNotIn("doubleclick", text)
        # プリセットは履歴に入らない
        self.assertFalse((Path(self.dir) / "profiles.json").exists())

    async def test_new_site_added_to_history_only_on_save(self) -> None:
        cookies = sys.modules["cookies"]
        await self.mgr.start("nico", self.URL)
        await self.mgr.cancel()
        self.assertIsNone(cookies.find_entry("nico"), "中止では履歴に入らない")
        await self.mgr.start("nico", self.URL)
        await self.mgr.commit()
        e = cookies.find_entry("nico")
        self.assertEqual((e["start_url"], e["domains"], e["preset"]), (self.URL, ["nicovideo.jp"], False))
        # 2 回目は履歴の定義を使う(start_url の指定は不要)
        await self.mgr.start("nico")
        self.assertEqual(FakeBrowser.instances[-1].started, [self.URL])

    async def test_commit_saves_only_site_cookies(self) -> None:
        info = await self.mgr.start("nico", self.URL, mobile=True)
        self.assertEqual((info["state"], info["profile"], info["mobile"]), ("running", "nico", True))
        b = FakeBrowser.instances[0]
        self.assertEqual((b.started, b.mobile), ([self.URL], True))
        res = await self.mgr.commit()
        self.assertEqual(res, {"profile": "nico", "saved": 1, "domains": ["nicovideo.jp"]})
        text = self.store().read_text()
        self.assertIn("#HttpOnly_.nicovideo.jp\tTRUE\t/\tTRUE", text)
        self.assertNotIn("google", text)
        self.assertTrue(is_private(self.store()))
        self.assertEqual((self.mgr.state, b.stopped, self.mgr.browser), ("idle", 1, None))
        self.assertNotIn("TOPSECRETVALUE", str(res))

    async def test_no_browser_while_idle_and_all_stopped_after(self) -> None:
        self.assertEqual(FakeBrowser.instances, [])
        await self.mgr.start("nico", self.URL)
        await self.mgr.commit()
        await self.mgr.start("nico", self.URL)
        await self.mgr.cancel()
        self.assertEqual(self.mgr.state, "idle")
        self.assertEqual([b.stopped for b in FakeBrowser.instances], [1, 1])

    async def test_only_one_session(self) -> None:
        await self.mgr.start("nico", self.URL)
        with self.assertRaises(self.s.SessionError) as cm:
            await self.mgr.start("other", self.URL)
        self.assertEqual(cm.exception.status, 409)
        self.assertEqual(self.mgr.info()["profile"], "nico")

    async def test_commit_without_session(self) -> None:
        with self.assertRaises(self.s.SessionError) as cm:
            await self.mgr.commit()
        self.assertEqual(cm.exception.status, 409)

    async def test_commit_without_cookies_keeps_browser(self) -> None:
        FakeBrowser.cookies = [ck(".google.com", "SID")]
        await self.mgr.start("nico", self.URL)
        with self.assertRaises(self.s.SessionError) as cm:
            await self.mgr.commit()
        self.assertEqual(cm.exception.status, 422)
        self.assertEqual((self.mgr.state, FakeBrowser.instances[0].stopped), ("running", 0))
        FakeBrowser.cookies = [ck(".nicovideo.jp", "user_session")]
        self.assertEqual((await self.mgr.commit())["saved"], 1)

    async def test_commit_error_tears_down(self) -> None:
        FakeBrowser.fail_get = True
        await self.mgr.start("nico", self.URL)
        with self.assertRaises(self.s.SessionError) as cm:
            await self.mgr.commit()
        self.assertEqual(cm.exception.status, 500)
        self.assertEqual((self.mgr.state, FakeBrowser.instances[0].stopped), ("idle", 1))
        self.assertFalse(self.store().exists())

    async def test_start_failure_returns_to_idle(self) -> None:
        FakeBrowser.fail_start = True
        with self.assertRaises(self.s.SessionError) as cm:
            await self.mgr.start("nico", self.URL)
        self.assertEqual(cm.exception.status, 500)
        self.assertEqual((self.mgr.state, FakeBrowser.instances[0].stopped), ("idle", 1))
        FakeBrowser.fail_start = False
        await self.mgr.start("nico", self.URL)

    async def test_start_failure_shows_reason_for_user(self) -> None:
        """利用者が直せる理由があれば、それを示す。"""
        error = RuntimeError("detail")
        error.user_message = "理由"
        with mock.patch.object(FakeBrowser, "start", side_effect=error), \
                self.assertRaises(self.s.SessionError) as cm:
            await self.mgr.start("nico", self.URL)
        self.assertEqual((cm.exception.status, cm.exception.message, self.mgr.state), (500, "理由", "idle"))

    async def test_cancel_saves_nothing(self) -> None:
        await self.mgr.start("nico", self.URL)
        await self.mgr.cancel()
        self.assertEqual((self.mgr.state, FakeBrowser.instances[0].stopped), ("idle", 1))
        self.assertFalse(self.store().exists())

    async def test_timeout_tears_down(self) -> None:
        mgr = self.s.SessionManager(FakeBrowser, timeout=0.2)
        await mgr.start("nico", self.URL)
        for _ in range(30):
            if mgr.state == "idle":
                break
            await asyncio.sleep(0.05)
        self.assertEqual((mgr.state, FakeBrowser.instances[0].stopped), ("idle", 1))

    async def test_cancel_while_committing(self) -> None:
        await self.mgr.start("nico", self.URL)
        self.mgr._state = "committing"
        with self.assertRaises(self.s.SessionError):
            await self.mgr.cancel()
        self.mgr._state = "running"


class ApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.dir = tempfile.mkdtemp()
        self.m = load_service("browser", self.dir)
        reset_fake()
        self.mgr = sys.modules["session"].SessionManager(FakeBrowser, timeout=3600)
        self.client = TestClient(TestServer(self.m.create_app(self.mgr)))
        await self.client.start_server()
        self.body = {"profile": "nico", "start_url": "https://account.nicovideo.jp/login", "mobile": True}

    async def asyncTearDown(self) -> None:
        await self.mgr.cancel()
        await self.client.close()

    async def test_full_flow(self) -> None:
        self.assertEqual((await (await self.client.get("/session")).json())["state"], "idle")
        self.assertEqual((await self.client.post("/session", json=self.body)).status, 200)
        self.assertTrue(FakeBrowser.instances[0].mobile)
        self.assertEqual((await self.client.post("/session", json=self.body)).status, 409)
        r = await self.client.post("/session/commit")
        self.assertEqual(r.status, 200)
        text = await r.text()
        self.assertEqual(json.loads(text)["saved"], 1)
        self.assertNotIn("TOPSECRETVALUE", text)
        self.assertTrue((Path(self.dir) / "nico.txt").exists())

    async def test_errors(self) -> None:
        self.assertEqual((await self.client.post("/session", data="x")).status, 400)
        self.assertEqual((await self.client.post("/session", json=[1])).status, 400)
        self.assertEqual((await self.client.post("/session", json={**self.body, "profile": "../x"})).status, 400)
        self.assertEqual((await self.client.post("/session/commit")).status, 409)
        await self.client.post("/session", json={**self.body, "mobile": "yes"})
        self.assertFalse(FakeBrowser.instances[0].mobile, "mobile は true のときだけ有効")
        FakeBrowser.cookies = []
        r = await self.client.post("/session/commit")
        self.assertEqual(r.status, 422)
        self.assertIn("cookie がありません", (await r.json())["message"])
        self.assertEqual((await self.client.delete("/session")).status, 200)
        self.assertFalse((Path(self.dir) / "nico.txt").exists())

    async def test_profiles(self) -> None:
        r = await self.client.get("/profiles")
        data = await r.json()
        self.assertEqual([p["name"] for p in data], ["youtube", "niconico", "instagram", "x", "bilibili"])
        self.assertTrue(all(p["saved_at"] is None for p in data))
        await self.client.post("/session", json={"profile": "niconico", "mobile": True})
        await self.client.post("/session/commit")
        await self.client.post("/session", json=self.body)          # 新しいサイト "nico"
        await self.client.post("/session/commit")
        data = {p["name"]: p for p in await (await self.client.get("/profiles")).json()}
        self.assertIsNotNone(data["niconico"]["saved_at"])
        self.assertFalse(data["nico"]["preset"])
        self.assertNotIn("TOPSECRETVALUE", json.dumps(data))
        # 削除: 履歴は消せる(cookie も)。プリセット・未知・不正な名前は消せない
        self.assertEqual((await self.client.delete("/profiles/niconico")).status, 400)
        self.assertEqual((await self.client.delete("/profiles/ghost")).status, 404)
        self.assertEqual((await self.client.delete("/profiles/..%2Fx")).status, 400)
        self.assertEqual((await self.client.delete("/profiles/nico")).status, 200)
        self.assertFalse((Path(self.dir) / "nico.txt").exists())
        self.assertTrue((Path(self.dir) / "niconico.txt").exists())

    async def test_cannot_delete_profile_in_use(self) -> None:
        await self.client.post("/session", json=self.body)
        await self.client.post("/session/commit")
        await self.client.post("/session", json={"profile": "nico", "mobile": True})
        self.assertEqual((await self.client.delete("/profiles/nico")).status, 409)

    async def test_websocket(self) -> None:
        ws = await self.client.ws_connect("/ws")
        self.assertTrue((await ws.receive()).type.name in ("CLOSE", "CLOSED"), "実行中でなければ閉じる")
        await self.client.post("/session", json=self.body)
        ws = await self.client.ws_connect("/ws")
        self.assertEqual(json.loads((await ws.receive()).data)["type"], "url")
        await ws.send_str(json.dumps({"type": "probe", "seq": 7, "x": 1, "y": 2}))
        reply = json.loads((await ws.receive()).data)
        self.assertEqual((reply["type"], reply["seq"]), ("probe", 7))
        await ws.send_str("not json")      # 不正な入力で接続が切れない
        await ws.send_str(json.dumps({"type": "text", "text": "a"}))
        await asyncio.sleep(0.1)
        self.assertEqual(FakeBrowser.instances[0].inputs[-1], {"type": "text", "text": "a"})
        self.assertEqual(len(FakeBrowser.instances[0].clients), 1)
        await ws.close()


if __name__ == "__main__":
    unittest.main()
