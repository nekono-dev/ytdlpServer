"""Windows 版のサーバ。入口・API・ダウンロードの実行・ログインを、1 つのプロセスのスレッドで動かす。

設定は環境変数に変えてから共用のモジュールを読み込むため、1 つのプロセスで 1 回だけ始められる。
設定を反映するには、プロセスを起動し直す。
"""
from __future__ import annotations

import asyncio
import os
import socket
import ssl
import sys
import threading
import time
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import app_config
import certs
import gateway
import netinfo
import store
from aiohttp import web

FROZEN_DIR = getattr(sys, "_MEIPASS", None)
WEB_DIR = Path(FROZEN_DIR) / "web" if FROZEN_DIR else Path(__file__).resolve().parents[2] / "web" / "src"
START_TIMEOUT = 30
STOP_TIMEOUT = 15
RENEW_INTERVAL = 60        # 証明書の期限と PC のアドレスを確かめる間隔 (秒)
CERTS = "certs"            # 発行元とサーバの証明書の置き場
SSL_PROBLEM = "ssl-problem"      # SSL を始められなかった理由。設定画面が読む
SSL_CONNECTED = "ssl-connected"  # ほかの端末が SSL でつながった印。証明書の画面が読む


def listen(port: int, wait: float) -> socket.socket:
    """ポートを開く。再起動の直後は、前のプロセスの通信が片付くまで使えないことがあるため、wait 秒まで待つ。"""
    end = time.monotonic() + wait
    while True:
        try:
            return gateway.listen(port)
        except OSError as e:
            if time.monotonic() >= end:
                msg = f"port: {port} 番は、ほかのアプリが使っているため開けません。別の番号にしてください。"
                raise app_config.ConfigError(msg) from e
            time.sleep(0.3)


def _ignore_reset(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    """相手が接続を切っただけのときに出る、Windows の asyncio の無害なエラーを出さない。"""
    if not isinstance(context.get("exception"), ConnectionResetError):
        loop.default_exception_handler(context)


class Secure:
    """SSL の待ち受けと、その証明書。"""

    def __init__(self, folder: Path, port: int, wait: float = 0) -> None:
        """ポートを開けないか、証明書を作れなければ、例外。"""
        self.folder, self.port = folder, port
        self.sock = listen(port, wait)
        try:
            self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.files = None
            self.loaded = b""
            self.renew()
        except BaseException:
            self.sock.close()
            raise

    def renew(self) -> None:
        """期限が近いときと PC のアドレスが変わったときに作り直し、次の接続から使う。"""
        self.files = certs.ensure(self.folder, socket.gethostname(), netinfo.lan_address())
        if (now := self.files.cert.read_bytes()) != self.loaded:
            self.context.load_cert_chain(self.files.cert, self.files.key)
            self.loaded = now


def open_secure(config: app_config.Config, data: Path, wait: float = 0) -> Secure | None:
    """SSL を有効にしていれば始める。始められないときは、理由を残して、HTTP だけで動く。"""
    (data / SSL_PROBLEM).unlink(missing_ok=True)
    if not config.ssl:
        return None
    try:
        return Secure(data / CERTS, config.ssl_port, wait)
    except app_config.ConfigError as e:   # ポートが使用中
        reason = str(e).removeprefix("port: ")
    except Exception as e:  # noqa: BLE001 (証明書を作れなくても、HTTP では動かす)
        reason = f"SSL を始められませんでした: {e}"
    print("ERROR:", reason)
    (data / SSL_PROBLEM).write_text(reason, encoding="utf-8")
    return None


def setup_info(secure: Secure | None) -> dict:
    """手順のページ (setup.html) に渡す値。"""
    if secure is None:
        return {"platform": "windows", "ssl": False}
    network = netinfo.network()
    address = network["address"]
    return {"platform": "windows", "ssl": True, "ssl_url": f"https://{address or '127.0.0.1'}:{secure.port}/",
            "name": socket.gethostname(), "network": network}


class Server:
    def __init__(self, config: app_config.Config, config_file: Path, data: Path, *, port_wait: float = 0) -> None:
        """準備をする。ポートを開けないときは、何も始めずに ConfigError。"""
        sock = listen(config.port, port_wait)
        self.secure = None
        try:
            os.environ.update(app_config.environment(config, data))
            # 環境変数を見て動きを決めるモジュールは、ここで初めて読み込む
            import api_app  # noqa: PLC0415
            import dispatch  # noqa: PLC0415
            import intakes  # noqa: PLC0415
            import login_app  # noqa: PLC0415
            import push  # noqa: PLC0415
            import worker_run  # noqa: PLC0415
            import ytdlp_process  # noqa: PLC0415
            from session import SessionManager  # noqa: PLC0415
            from thread_backend import ThreadBackend, release_all_leases  # noqa: PLC0415
            from windows_browser import WindowsBrowser, remove_leftovers  # noqa: PLC0415

            ytdlp_process.relocate = partial(app_config.relocate, config_file)
            for folder in ("cookies", "settings"):
                (data / folder).mkdir(parents=True, exist_ok=True)
            remove_leftovers()
            self.client = store.connect(f"sqlite:{data / 'data.db'}")
            api_app.redis_client = worker_run.redis_client = self.client
            self.secure = open_secure(config, data, port_wait)
            api_app.setup_info = lambda: setup_info(self.secure)
            api_app.ca_certificate = lambda: self.secure.files.ca if self.secure else None
            release_all_leases(self.client)
            if interrupted := intakes.recover(self.client):
                print("WARNING: marked interrupted requests as failed:", interrupted)
            self.thumbnails = api_app.THUMBNAILS
            self.push = push
            self.dispatcher = dispatch.Dispatcher(dispatch.Config(), ThreadBackend(), self.client)
            self.app = gateway.create_app(
                api_app.app, login_app.create_app(SessionManager(WindowsBrowser)), WEB_DIR, config.allowed_hosts,
                connected=(data / SSL_CONNECTED).touch)
        except BaseException:
            sock.close()
            if self.secure:
                self.secure.sock.close()
            raise
        self.sock, self.port = sock, config.port
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Event | None = None
        self._ready = threading.Event()
        self._error: BaseException | None = None
        self._web = threading.Thread(target=self._run_web, name="web", daemon=True)
        self._jobs = threading.Thread(target=self.dispatcher.run, name="dispatcher", daemon=True)

    def start(self) -> None:
        self._web.start()
        if not self._ready.wait(START_TIMEOUT) or self._error:
            msg = f"could not start the web server: {self._error}"
            raise RuntimeError(msg)
        self._jobs.start()
        threading.Thread(target=self.thumbnails.prune_forever, args=(self.client,), daemon=True).start()
        threading.Thread(target=self.push.send_forever, args=(self.client,), name="push", daemon=True).start()
        if self.secure:
            threading.Thread(target=self._renew_forever, name="certs", daemon=True).start()
        print("INFO: started. port:", self.port, f"ssl: {self.secure.port}" if self.secure else "")

    def _renew_forever(self) -> None:
        while True:
            time.sleep(RENEW_INTERVAL)
            try:
                self.secure.renew()
            except Exception as e:  # noqa: BLE001 (次の回で、もう一度確かめる)
                print("WARNING: could not renew the certificate:", e)

    def _run_web(self) -> None:
        try:
            asyncio.run(self._serve())
        except BaseException as e:  # noqa: BLE001
            print("ERROR: web server stopped:", repr(e))
            self._error = e
        finally:
            self._ready.set()

    async def _serve(self) -> None:
        self._loop, self._stop = asyncio.get_running_loop(), asyncio.Event()
        self._loop.set_exception_handler(_ignore_reset)
        # 終わるときに、開いたままの画面との通信を長く待たない
        runner = web.AppRunner(self.app, access_log=None, shutdown_timeout=2)
        await runner.setup()
        try:
            await web.SockSite(runner, self.sock).start()
            if self.secure:
                await web.SockSite(runner, self.secure.sock, ssl_context=self.secure.context).start()
            self._ready.set()
            await self._stop.wait()
        finally:
            await runner.cleanup()   # ログイン用ブラウザもここで止まる

    def stop(self) -> None:
        """受け付けをやめ、動いているダウンロードとブラウザを止める。

        解析の途中のものは待たない。プロセスが終わると一緒に止まり、次の起動で失敗として示される。
        """
        print("INFO: stopping")
        self.dispatcher.stop()
        if self._loop and self._stop:
            self._loop.call_soon_threadsafe(self._stop.set)
        for thread in (self._web, self._jobs):
            if thread.is_alive():
                thread.join(STOP_TIMEOUT)
                if thread.is_alive():
                    print("WARNING: did not stop in time:", thread.name)
        print("INFO: stopped")
