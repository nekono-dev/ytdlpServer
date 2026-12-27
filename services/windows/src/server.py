"""Windows 版のサーバ。入口・API・ダウンロードの実行・ログインを、1 つのプロセスのスレッドで動かす。

設定は環境変数に変えてから共用のモジュールを読み込むため、1 つのプロセスで 1 回だけ始められる。
設定を反映するには、プロセスを起動し直す。
"""
from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import app_config
import gateway
import store
from aiohttp import web

if TYPE_CHECKING:
    import socket

FROZEN_DIR = getattr(sys, "_MEIPASS", None)
WEB_DIR = Path(FROZEN_DIR) / "web" if FROZEN_DIR else Path(__file__).resolve().parents[2] / "web" / "src"
START_TIMEOUT = 30
STOP_TIMEOUT = 15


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


class Server:
    def __init__(self, config: app_config.Config, config_file: Path, data: Path, *, port_wait: float = 0) -> None:
        """準備をする。ポートを開けないときは、何も始めずに ConfigError。"""
        sock = listen(config.port, port_wait)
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
            api_app.setup_info = lambda: {"platform": "windows", "ssl": False}
            release_all_leases(self.client)
            if interrupted := intakes.recover(self.client):
                print("WARNING: marked interrupted requests as failed:", interrupted)
            self.thumbnails = api_app.THUMBNAILS
            self.push = push
            self.dispatcher = dispatch.Dispatcher(dispatch.Config(), ThreadBackend(), self.client)
            self.app = gateway.create_app(
                api_app.app, login_app.create_app(SessionManager(WindowsBrowser)), WEB_DIR, config.allowed_hosts)
        except BaseException:
            sock.close()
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
        print("INFO: started. port:", self.port)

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
