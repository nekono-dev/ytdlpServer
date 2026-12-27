"""Windows 版の入口。画面のファイル・API・ログインの操作を、1 つのポートで受ける。

Docker 版の web (nginx) と同じ振り分けと応答のヘッダにする。認証が無いため、
LAN の端末とこの PC 以外からの要求と、別のサイトのページからの操作を断る。
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING
from urllib.parse import unquote_to_bytes, urlsplit

from aiohttp import web
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Response as WsgiResponse

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable
    from pathlib import Path
    from wsgiref.types import WSGIApplication

    Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]

LAN = tuple(ipaddress.IPv4Network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8"))
API_PATHS = "download|schedule|auth|jobs|settings|push|setup"
# 解析の完了を待つ API は数分かかることがある。その間も、画面の更新を受けられる数にする
API_THREADS = 8
HEADERS = {
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
# 通信の区切り方を示すヘッダ。aiohttp が付け直す
HOP_HEADERS = ("connection", "content-length", "transfer-encoding", "date", "server")


def is_lan(address: str | None) -> bool:
    """LAN 用か、この PC 自身を指す 127.x の IPv4 アドレスか。"""
    try:
        ip = ipaddress.IPv4Address(address or "")
    except ValueError:
        return False
    return any(ip in network for network in LAN)


def own_names(extra: Iterable[str] = ()) -> frozenset[str]:
    """この PC の呼び名。extra は、設定ファイルで足した名前。"""
    name = socket.gethostname().lower()
    return frozenset({"localhost", name, f"{name}.local", *(n.lower().rstrip(".") for n in extra)})


def is_own_host(host: str, names: frozenset[str], own_address: str) -> bool:
    """要求の宛先が、この PC を指すか。外部の名前の向き先を、この PC に変えたページを断る。"""
    try:
        name = (urlsplit(f"//{host}").hostname or "").rstrip(".")
    except ValueError:
        return False
    return name in names or name == own_address or is_lan(name)


def is_other_site(origin: str, host: str) -> bool:
    """別のサイトのページから来た要求か。Origin が無ければ、ショートカットや curl とみなす。"""
    scheme, _, site = origin.lower().partition("://")
    return bool(origin) and (scheme not in ("http", "https") or not site or site != host.lower())


def addresses(request: web.Request) -> tuple[str, str]:
    """実際の通信相手と、受けた側 (この PC) のアドレス。転送を示すヘッダは誰でも書けるため使わない。"""
    if request.transport is None:
        return "", ""
    peer, own = (request.transport.get_extra_info(name) for name in ("peername", "sockname"))
    return peer[0] if peer else "", own[0] if own else ""


def refusal(request: web.Request, names: frozenset[str]) -> str:
    """断る理由。受け付けるなら空文字。"""
    remote, own_address = addresses(request)
    if not is_lan(remote) and (not remote or remote != own_address):
        return "LAN の外からは使えません。"
    host = request.headers.get("Host", "")
    if not is_own_host(host, names, own_address):
        return "このホスト名では開けません。PC の IP アドレスで開いてください。"
    # 見るだけの要求は、ブラウザが別のサイトへ応答を渡さないため通す。WebSocket は GET で始まるが操作できる
    changes = (request.method not in ("GET", "HEAD") or "Upgrade" in request.headers
               or request.path == "/login/ws")
    if changes and is_other_site(request.headers.get("Origin", ""), host):
        return "別のサイトからの操作は受け付けません。"
    return ""


async def add_headers(request: web.Request, response: web.StreamResponse) -> None:
    """すべての応答に付ける。断った応答とエラーにも付く。"""
    response.headers.update(HEADERS)
    # 更新した画面がすぐ使われるよう、毎回確かめさせる。サムネイルは api の指定に任せる
    if not request.path.startswith("/jobs/thumbnails/"):
        response.headers["Cache-Control"] = "no-cache"


def call_wsgi(app: WSGIApplication, request: web.Request, body: bytes) -> web.Response:
    """API (Flask) を、このスレッドの中で直接呼ぶ。別のポートで待ち受けると、入口の確認を通らない経路になる。"""
    builder = EnvironBuilder(
        method=request.method, query_string=request.rel_url.raw_query_string,
        headers=[(k, v) for k, v in request.headers.items() if k.lower() not in HOP_HEADERS],
        input_stream=None, data=body)
    environ = builder.get_environ()
    environ.update({
        "PATH_INFO": unquote_to_bytes(request.rel_url.raw_path).decode("latin-1"),
        "HTTP_HOST": request.headers["Host"], "REMOTE_ADDR": addresses(request)[0]})
    result = WsgiResponse.from_app(app, environ, buffered=True)
    response = web.Response(status=result.status_code, body=result.get_data())
    response.headers.clear()
    for name, value in result.headers:
        if name.lower() not in HOP_HEADERS:
            response.headers.add(name, value)
    return response


def create_app(api: WSGIApplication, login: web.Application, web_dir: Path,
               allowed_hosts: Iterable[str] = (),
               connected: Callable[[], None] = lambda: None) -> web.Application:
    """connected は、ほかの端末が SSL でつながるたびに呼ぶ (証明書の画面に示すため)。"""
    names = own_names(allowed_hosts)
    executor = ThreadPoolExecutor(max_workers=API_THREADS, thread_name_prefix="api")

    @web.middleware
    async def only_lan(request: web.Request, handler: Handler) -> web.StreamResponse:
        if reason := refusal(request, names):
            return web.json_response({"message": reason}, status=403)
        remote, own_address = addresses(request)
        if request.secure and remote != own_address and not remote.startswith("127."):
            connected()
        return await handler(request)

    async def call_api(request: web.Request) -> web.Response:
        body = await request.read()
        return await asyncio.get_running_loop().run_in_executor(executor, call_wsgi, api, request, body)

    async def index(_: web.Request) -> web.FileResponse:
        return web.FileResponse(web_dir / "index.html")

    async def close(_: web.Application) -> None:
        executor.shutdown(wait=False, cancel_futures=True)

    app = web.Application(middlewares=[only_lan])
    app.on_response_prepare.append(add_headers)
    app.on_cleanup.append(close)
    app.add_subapp("/login", login)
    app.add_routes([
        web.route("*", f"/{{service:{API_PATHS}}}{{rest:(/.*)?}}", call_api),
        web.get("/", index), web.static("/", web_dir)])
    return app


def listen(port: int) -> socket.socket:
    """LAN からの待ち受けを始める。

    IPv4 だけにする。IPv6 は LAN の端末も公開アドレスを使い、アドレスで LAN かどうかを判断できない。
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):   # Windows では、指定しないと他のアプリと同じポートを分け合う
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", port))  # noqa: S104
    except BaseException:
        sock.close()
        raise
    return sock
