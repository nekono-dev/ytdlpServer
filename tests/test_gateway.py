"""Windows 版の入口 (services/windows/src/gateway.py)。仕様は lan-access。"""
import asyncio
import json
import re
import socket
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiohttp import ClientSession, WSServerHandshakeError, web
from aiohttp.test_utils import TestClient, TestServer
from flask import Flask, Response, request
from helpers import ROOT, FakeRedis, load_service

SRC = str(ROOT / "services/windows/src")
NGINX = (ROOT / "services/web/nginx/default.conf").read_text(encoding="utf-8")
PC = "192.168.1.10"
PHONE = "192.168.1.20"


def stub_api() -> Flask:
    """受け取ったものをそのまま返す API。"""
    app = Flask(__name__)

    @app.route("/<path:path>", methods=["GET", "POST", "PUT", "DELETE"])
    def echo(path: str) -> Response:
        response = Response(json.dumps({
            "path": path, "query": request.query_string.decode(), "body": request.get_data().decode(),
            "method": request.method, "host": request.host, "type": request.headers.get("Content-Type"),
            "remote": request.remote_addr}), status=201, mimetype="application/json")
        response.headers.add("X-Two", "1")
        response.headers.add("X-Two", "2")
        return response
    return app


class GatewayCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        sys.modules.pop("gateway", None)
        sys.path.insert(0, SRC)
        self.addCleanup(sys.path.remove, SRC)
        self.g = __import__("gateway")
        self.real_addresses = self.g.addresses
        self.peer, self.own = PHONE, PC   # 通信相手と、受けた側のアドレス

    async def open(self, api: object, login: web.Application | None = None, **options: object) -> TestClient:
        login = login or web.Application()
        app = self.g.create_app(api, login, ROOT / "services/web/src", **options)
        patch = mock.patch.object(self.g, "addresses", lambda _: (self.peer, self.own))
        patch.start()
        self.addCleanup(patch.stop)
        client = TestClient(TestServer(app))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        return client


def login_app() -> web.Application:
    async def ws(request: web.Request) -> web.WebSocketResponse:
        response = web.WebSocketResponse()
        await response.prepare(request)
        await response.send_str("hello")
        await response.close()
        return response

    async def session(_: web.Request) -> web.Response:
        return web.json_response({"state": "idle"})

    app = web.Application()
    app.add_routes([web.get("/ws", ws), web.get("/session", session), web.post("/session", session)])
    return app


class AccessTest(GatewayCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = await self.open(stub_api(), login_app(), allowed_hosts=["Media.Example.com"])

    async def status(self, path: str = "/", method: str = "GET", host: str = f"{PC}:8080", **headers: str) -> int:
        r = await self.client.request(method, path, headers={"Host": host, **headers})
        self.last = await r.text()
        for name, value in self.g.HEADERS.items():
            self.assertEqual(r.headers[name], value, "断った応答にも付ける")
        return r.status

    async def ws(self, host: str = f"{PC}:8080", **headers: str) -> object:
        """つながれば受け取った文字、断られたら状態コード。"""
        try:
            async with self.client.ws_connect("/login/ws", headers={"Host": host, **headers}) as ws:
                return await ws.receive_str()
        except WSServerHandshakeError as e:
            return e.status

    async def test_remote_address(self) -> None:
        for peer, allowed in ((PHONE, True), ("10.1.2.3", True), ("172.16.0.1", True), ("172.31.255.254", True),
                              ("169.254.3.4", True), ("127.0.0.1", True), ("172.32.0.1", False),
                              ("203.0.113.5", False), ("100.64.0.1", False), ("192.0.0.1", False), ("::1", False),
                              ("::ffff:192.168.1.2", False), ("", False)):
            self.peer = peer
            with self.subTest(peer=peer):
                for path, ok in (("/", 200), ("/jobs", 201), ("/login/session", 200), ("/app.js", 200)):
                    self.assertEqual(await self.status(path), ok if allowed else 403, path)
                self.assertEqual(await self.ws(), "hello" if allowed else 403)

    async def test_the_pc_itself_on_another_network(self) -> None:
        """VPN などのアドレスでも、PC 自身からなら使える。同じ網の別の端末は使えない。"""
        self.own = self.peer = "100.64.0.1"
        self.assertEqual(await self.status(host="100.64.0.1:8080"), 200)
        self.peer = "100.64.0.2"
        self.assertEqual(await self.status(host="100.64.0.1:8080"), 403)

    async def test_forwarded_headers_are_not_used(self) -> None:
        self.peer = "203.0.113.5"
        for name in ("X-Forwarded-For", "X-Real-IP", "Forwarded"):
            self.assertEqual(await self.status(**{name: PHONE}), 403)
            self.assertEqual(await self.ws(**{name: PHONE}), 403)
        self.peer = PHONE
        self.assertEqual(await self.status(**{"X-Forwarded-For": "203.0.113.5"}), 200)

    async def test_host_name(self) -> None:
        name = socket.gethostname()
        for host, allowed in (
                (PC, True), (f"{PC}:8080", True), ("127.0.0.1:9", True), ("localhost:8080", True), ("LocalHost", True),
                (name, True), (f"{name.upper()}:8080", True), (f"{name}.local:8080", True), (f"{name}.local.", True),
                ("media.example.com:8080", True), ("evil.example", False), (f"{name}.evil.example", False),
                (f"{PC}.evil.example", False), (f"{PC}@evil.example", False), ("203.0.113.5", False),
                ("[::1]:8080", False), ("[", False), ("0xC0A8010A", False)):
            with self.subTest(host=host):
                self.assertEqual(await self.status(host=host), 200 if allowed else 403)
                self.assertEqual(await self.status("/download", "POST", host=host), 201 if allowed else 403)
                self.assertEqual(await self.ws(host=host), "hello" if allowed else 403)

    async def test_real_connection_is_from_the_pc_itself(self) -> None:
        with mock.patch.object(self.g, "addresses", self.real_addresses):
            self.assertEqual(await self.status(host="127.0.0.1"), 200)
            await self.status("/jobs", host="127.0.0.1")
            self.assertEqual(json.loads(self.last)["remote"], "127.0.0.1")

    async def test_missing_host_is_refused(self) -> None:
        port = self.client.server.port
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET / HTTP/1.0\r\n\r\n")
        self.assertIn(b" 403 ", await reader.readline())
        writer.close()

    async def test_other_site(self) -> None:
        host = f"{PC}:8080"
        evil, own = "https://evil.example", f"http://{host}"
        for method, path, origin, want in (
                ("POST", "/download/retry", evil, 403), ("DELETE", "/jobs?status=completed", evil, 403),
                ("PUT", "/settings/default", evil, 403), ("POST", "/login/session", evil, 403),
                ("POST", "/download/retry", "null", 403), ("POST", "/download/retry", f"http://{PC}:9999", 403),
                ("GET", "/jobs", evil, 201),   # 見るだけの要求。応答はブラウザが別のサイトへ渡さない
                ("POST", "/download/retry", own, 201), ("POST", "/login/session", own, 200)):
            with self.subTest(method=method, path=path, origin=origin):
                self.assertEqual(await self.status(path, method, Origin=origin), want)
        self.assertEqual(await self.status("/download/retry", "POST"), 201, "Origin の無いショートカットは通す")
        self.assertEqual(await self.ws(Origin=evil), 403)
        self.assertEqual(await self.status("/login/ws", Origin=evil), 403)
        self.assertEqual(await self.status("/login/%77s", Upgrade="websocket", Origin=evil), 403)
        self.assertEqual(await self.ws(Origin=own), "hello")
        self.assertEqual(await self.ws(), "hello")

    async def test_reason_is_json(self) -> None:
        self.assertEqual(await self.status("/download", "POST", Origin="https://evil.example"), 403)
        self.assertEqual(json.loads(self.last), {"message": "別のサイトからの操作は受け付けません。"})

    async def test_port_in_use_is_an_error(self) -> None:
        sock = self.g.listen(0)
        self.addCleanup(sock.close)
        sock.listen()
        self.assertEqual(sock.family, socket.AF_INET)
        with self.assertRaises(OSError):
            self.g.listen(sock.getsockname()[1])


class SslTest(GatewayCase):
    """SSL のポート (services/windows/src/server.py の Secure)。HTTP と同じ入口を、もう 1 つのポートでも受ける。"""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        try:
            import cryptography  # noqa: F401
        except ImportError:
            self.skipTest("cryptography is not installed")
        for path in (SRC, str(ROOT / "services/common")):
            sys.path.insert(0, path)
            self.addCleanup(sys.path.remove, path)
        for name in ("app_config", "certs", "netinfo", "store", "server"):
            sys.modules.pop(name, None)
        self.server, self.config = __import__("server"), __import__("app_config")
        self.data = Path(tempfile.mkdtemp())
        patch = mock.patch.object(self.server.netinfo, "lan_address", return_value=PC)
        patch.start()
        self.addCleanup(patch.stop)

    def open_secure(self, **values: object) -> object:
        config = self.config.Config(yt_dlp="", download_dir="", **{"ssl": True, "ssl_port": 0, **values})
        secure = self.server.open_secure(config, self.data)
        if secure:
            self.addCleanup(secure.sock.close)
        return secure

    async def test_same_entrance_over_http_and_ssl(self) -> None:
        secure = self.open_secure()
        connected = []
        app = self.g.create_app(stub_api(), login_app(), ROOT / "services/web/src", connected=lambda: connected.append(1))
        runner = web.AppRunner(app)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        plain = self.g.listen(0)
        secure.sock.listen()
        await web.SockSite(runner, plain).start()
        await web.SockSite(runner, secure.sock, ssl_context=secure.context).start()
        trust = ssl.create_default_context(cafile=str(secure.files.ca))
        bases = (f"http://127.0.0.1:{plain.getsockname()[1]}", f"https://127.0.0.1:{secure.sock.getsockname()[1]}")
        patch = mock.patch.object(self.g, "addresses", lambda _: (self.peer, self.own))
        patch.start()
        self.addCleanup(patch.stop)
        async with ClientSession() as client:
            for base in bases:
                with self.subTest(base=base):
                    self.peer = PHONE
                    before = len(connected)
                    for path, status in (("/", 200), ("/setup.html", 200), ("/jobs", 201)):
                        async with client.get(base + path, ssl=trust) as r:
                            self.assertEqual(r.status, status, path)
                    async with client.ws_connect(f"{base}/login/ws", ssl=trust, headers={"Origin": base}) as ws:
                        self.assertEqual(await ws.receive_str(), "hello")
                    self.assertEqual(len(connected) > before, base.startswith("https"))
                    self.peer = "203.0.113.5"
                    before = len(connected)
                    async with client.get(base + "/jobs", ssl=trust) as r:
                        self.assertEqual(r.status, 403)
                    self.assertEqual(len(connected), before)
            self.peer = self.own   # この PC 自身からは、つながった印にしない
            before = len(connected)
            async with client.get(bases[1] + "/", ssl=trust) as r:
                self.assertEqual((r.status, len(connected)), (200, before))

    async def test_disabled_and_unavailable_port(self) -> None:
        self.assertIsNone(self.open_secure(ssl=False))
        busy = self.g.listen(0)
        self.addCleanup(busy.close)
        busy.listen()
        self.assertIsNone(self.open_secure(ssl_port=busy.getsockname()[1]))
        self.assertIn("ほかのアプリが使っている", (self.data / self.server.SSL_PROBLEM).read_text(encoding="utf-8"))
        self.assertIsNotNone(self.open_secure())
        self.assertFalse((self.data / self.server.SSL_PROBLEM).exists())

    async def test_setup_info(self) -> None:
        self.assertEqual(self.server.setup_info(None), {"platform": "windows", "ssl": False})
        secure = self.open_secure(ssl_port=0)
        network = {"address": PC}
        with mock.patch.object(self.server.netinfo, "network", return_value=network):
            info = self.server.setup_info(secure)
        self.assertEqual((info["ssl_url"], info["network"]), (f"https://{PC}:0/", network))


class ForwardTest(GatewayCase):
    async def test_api_gets_the_request_as_sent(self) -> None:
        client = await self.open(stub_api())
        r = await client.post("/jobs/a%2Fb%20%E5%8B%95?x=%E7%94%BB&y=1", data=b'{"a": 1}',
                              headers={"Host": PC, "Content-Type": "application/json"})
        self.assertEqual((r.status, r.headers.getall("X-Two")), (201, ["1", "2"]))
        self.assertEqual(await r.json(), {
            "path": "jobs/a/b 動", "query": "x=%E7%94%BB&y=1", "body": '{"a": 1}', "method": "POST", "host": PC,
            "type": "application/json", "remote": self.peer})
        r = await client.put("/settings/default", data=b"x" * (1024**2 + 1), headers={"Host": PC})
        self.assertEqual(r.status, 413)

    async def test_paths_go_where_nginx_sends_them(self) -> None:
        pattern = re.compile(re.search(r"location ~ (\S+) \{\s+proxy_pass \$api", NGINX)[1])
        client = await self.open(stub_api())
        for path in ("/download", "/download/retry", "/schedule", "/auth/profiles", "/jobs/", "/settings/sites/x",
                     "/jobsx", "/", "/index.html", "/app.js", "/none", "/icons/none"):
            with self.subTest(path=path):
                r = await client.get(path, headers={"Host": PC})
                self.assertEqual(r.status == 201, bool(pattern.search(path)))

    async def test_static_files(self) -> None:
        client = await self.open(stub_api())
        for path, kind in (("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css"),
                           ("/manifest.json", "application/json")):
            r = await client.get(path, headers={"Host": PC})
            self.assertEqual((r.status, r.content_type), (200, kind), path)
        for path in ("/../nginx/default.conf", "/%2e%2e/nginx/default.conf", "/..%5cnginx%5cdefault.conf", "/icons"):
            r = await client.get(path, headers={"Host": PC})
            self.assertIn(r.status, (403, 404), path)

    async def test_headers_and_origin_match_nginx(self) -> None:
        """Docker 版の入口 (nginx の設定) と同じ結果になる。"""
        fixed = dict(re.findall(r'add_header (\S+) "?([^"$]+?)"? always;', NGINX))
        self.assertEqual(self.g.HEADERS, fixed)
        same = re.search(r'"~\*(\S+)"\s+0;', NGINX)[1]
        for origin in ("", "http://a:1", "https://A:1", "http://a", "http://a:1/", "null", "ftp://a:1", "http://", "x"):
            for host in ("a:1", "a", "A:1"):
                key = f"{origin}|{host}"
                own = key.startswith("|") or re.search(same, key, re.IGNORECASE)
                self.assertEqual(self.g.is_other_site(origin, host), not own, key)

    async def test_real_api(self) -> None:
        store = FakeRedis()
        api = load_service("api", tempfile.mkdtemp(), store)
        client = await self.open(api.app)
        headers = {"Host": PC}
        r = await client.get("/jobs", headers=headers)
        self.assertEqual((r.status, (await r.json())["jobs"]), (200, []))
        self.assertEqual(r.headers.getall("Cache-Control"), ["no-cache"])
        r = await client.post("/download", json={"url": "-x"}, headers=headers)
        self.assertEqual(r.status, 400)
        r = await client.head("/jobs", headers=headers)
        self.assertEqual((r.status, await r.read()), (200, b""))
        name = "a.jpg"
        (Path(api.THUMBNAILS.directory) / name).write_bytes(b"jpeg")
        r = await client.get(f"/jobs/thumbnails/{name}", headers=headers)
        self.assertEqual((r.status, r.content_type, await r.read()), (200, "image/jpeg", b"jpeg"))
        self.assertIn("private", r.headers["Cache-Control"])
        r = await client.get(f"/jobs/thumbnails/{name}", headers={**headers, "If-None-Match": r.headers["ETag"]})
        self.assertEqual(r.status, 304)
        r = await client.get("/jobs/thumbnails/..%2Fsites.json", headers=headers)
        self.assertEqual(r.status, 405)


if __name__ == "__main__":
    unittest.main()
