"""操作ページの E2E 用。実ブラウザの代わりに偽のブラウザで、制御 API を起動する。

`/test/*` はテスト専用。偽のブラウザの振る舞いを変え、受け取った入力を読み出す。
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aiohttp import web
from helpers import load_service
from test_browser import FakeBrowser, reset_fake

PORT = 18080


class ScriptedBrowser(FakeBrowser):
    """押した場所の応答と、起動の遅れを指定できる偽のブラウザ。"""

    editable: object = True
    probe_delay = 0.0
    start_delay = 0.0

    async def start(self, start_url: str) -> None:
        await asyncio.sleep(ScriptedBrowser.start_delay)
        await super().start(start_url)

    async def handle_input(self, m: dict, client: web.WebSocketResponse) -> None:
        self.inputs.append(m)
        if m.get("type") == "probe":
            await asyncio.sleep(ScriptedBrowser.probe_delay)
            await client.send_str(json.dumps({
                "type": "probe", "seq": m.get("seq"), "editable": ScriptedBrowser.editable}))


async def configure(request: web.Request) -> web.Response:
    """指定の無い項目は既定に戻す。"""
    form = await request.json()
    ScriptedBrowser.editable = form.get("editable", True)
    ScriptedBrowser.probe_delay = form.get("probe_delay", 0)
    ScriptedBrowser.start_delay = form.get("start_delay", 0)
    FakeBrowser.fail_start = form.get("fail_start", False)
    return web.json_response({})


async def inputs(_: web.Request) -> web.Response:
    return web.json_response(FakeBrowser.instances[-1].inputs)


async def move(request: web.Request) -> web.Response:
    """サイトの中で別のページへ移ったことを、操作ページへ知らせる。"""
    browser = FakeBrowser.instances[-1]
    for ws in list(browser.clients):
        await ws.send_str(json.dumps({"type": "url", "url": (await request.json())["url"]}))
    return web.json_response({"clients": len(browser.clients)})


def create_fake_app() -> web.Application:
    """偽のブラウザをつないだ制御 API。"""
    module = load_service("browser", tempfile.mkdtemp())
    reset_fake()
    manager = sys.modules["session"].SessionManager(ScriptedBrowser, timeout=3600)
    app = module.create_app(manager)
    app.add_routes([web.post("/test/config", configure), web.get("/test/inputs", inputs), web.post("/test/move", move)])
    return app


def main() -> None:
    web.run_app(create_fake_app(), host="127.0.0.1", port=PORT, print=None)


if __name__ == "__main__":
    main()
