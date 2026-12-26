"""Docker 版のログイン用ブラウザの起動。本体は login_app.py。"""
from __future__ import annotations

import os

from aiohttp import web

from browser import ChromiumBrowser
from login_app import create_app
from session import SessionManager

PORT = int(os.environ.get("PORT", "8080"))
SESSION_TIMEOUT = int(os.environ.get("SESSION_TIMEOUT", "900"))

if __name__ == "__main__":
    print("INFO: Start browser server port:", PORT)
    web.run_app(create_app(SessionManager(ChromiumBrowser, SESSION_TIMEOUT)),
                host="0.0.0.0", port=PORT, print=None)
