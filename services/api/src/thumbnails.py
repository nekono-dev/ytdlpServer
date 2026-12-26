"""状況の一覧に出すサムネイル。小さくしてコンテナの中に置き、ジョブの記録が消えたら消す。

一覧に出たジョブの分だけを、裏で少しずつ取得する。永続化はせず、api の起動時にも空にする。
"""
from __future__ import annotations

import io
import ipaddress
import json
import os
import shutil
import socket
import tempfile
import threading
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from PIL import Image

if TYPE_CHECKING:
    from redis import Redis

DIR = Path(os.environ.get("THUMBNAIL_DIR", str(Path(tempfile.gettempdir()) / "ytdlp-thumbnails")))
URL_PREFIX = "/jobs/thumbnails/"
SIZE = (320, 180)
MIN_WIDTH = 240  # 表示する幅の 3 倍 (高精細な画面用)
MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000
TIMEOUT = 10
PRUNE_INTERVAL = 30
STATES = ("in_progress", "failed", "completed")


def pick_url(entry: dict) -> str:
    """yt-dlp の解析結果から、表示に足りる大きさのうち最も小さい画像の URL を選ぶ。無ければ空文字。"""
    images = [t for t in entry.get("thumbnails") or [] if isinstance(t, dict) and t.get("url")]
    sized = [t for t in images if isinstance(t.get("width"), int) and t["width"] >= MIN_WIDTH]
    if sized:
        url = min(sized, key=lambda t: t["width"])["url"]
    else:
        url = entry.get("thumbnail") or (images[-1]["url"] if images else "")
    return url if isinstance(url, str) and url.startswith(("http://", "https://")) else ""


def check_public(url: str) -> None:
    """動画サイトの返す URL で、LAN やほかのコンテナへ要求を送らせない。"""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        msg = "unsupported thumbnail url"
        raise ValueError(msg)
    for info in socket.getaddrinfo(parts.hostname, None, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(info[4][0].partition("%")[0]).is_global:
            msg = "thumbnail host is not public"
            raise ValueError(msg)


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201, PLR0913
        check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str) -> bytes:
    check_public(url)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})  # noqa: S310
    with urllib.request.build_opener(_Redirects).open(request, timeout=TIMEOUT) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        msg = "thumbnail is too large"
        raise ValueError(msg)
    return data


def shrink(data: bytes) -> bytes:
    """小さな JPEG に作り直す。画像でないものは、ここで失敗する。"""
    with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP", "GIF", "AVIF")) as image:
        if image.width * image.height > MAX_PIXELS:
            msg = "thumbnail has too many pixels"
            raise ValueError(msg)
        image.draft("RGB", SIZE)
        small = image.convert("RGB")
    small.thumbnail(SIZE)
    out = io.BytesIO()
    small.save(out, "JPEG", quality=75)
    return out.getvalue()


class Thumbnails:
    def __init__(self, directory: Path = DIR) -> None:
        # 前の起動で残ったものは、どのジョブのものか分からないので消す
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True)
        self.directory = directory
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="thumbnail")
        self.lock = threading.Lock()
        self.names: dict[str, str] = {}  # ジョブ id → ファイル名。取得中と失敗は空文字

    def path(self, job_id: str, url: str) -> str:
        """画像を読む URL。まだ無ければ空文字を返し、裏で取得を始める。失敗したものは繰り返さない。"""
        with self.lock:
            if job_id in self.names:
                name = self.names[job_id]
                return URL_PREFIX + name if name else ""
            if not url:
                return ""
            self.names[job_id] = ""
        self.executor.submit(self._load, job_id, url)
        return ""

    def _load(self, job_id: str, url: str) -> None:
        try:
            data = shrink(fetch(url))
            name = uuid.uuid4().hex + ".jpg"
            with self.lock:
                if job_id in self.names:  # 取得を待つ間に記録が消えていたら、保存しない
                    (self.directory / name).write_bytes(data)
                    self.names[job_id] = name
        except Exception as e:
            print("WARNING: failed to get thumbnail:", job_id, type(e).__name__, e)

    def prune(self, client: Redis) -> None:
        """Redis の記録が消えたジョブの画像を消す。"""
        with self.lock:
            ids = list(self.names)
        if not ids:
            return
        # ジョブが進む向き (キュー → 取り出し中 → 記録) に確かめる。逆だと、途中で進んだものを見落とす
        waiting = set()
        for key in ("ytdlp:queue", *client.scan_iter(match="ytdlp:processing:*")):
            for text in client.lrange(key, 0, -1):
                try:
                    waiting.add(str(json.loads(text)["id"]))
                except (ValueError, KeyError, TypeError):
                    continue
        for job_id in ids:
            if job_id in waiting or client.exists(*(f"ytdlp:jobs:{s}:{job_id}" for s in STATES)):
                continue
            with self.lock:
                name = self.names.get(job_id, "")
                if name:
                    try:
                        (self.directory / name).unlink(missing_ok=True)
                    except PermissionError:   # Windows では、送っている間は消せない。次の回に消す
                        continue
                self.names.pop(job_id, None)

    def prune_forever(self, client: Redis) -> None:
        wait = threading.Event()
        while not wait.wait(PRUNE_INTERVAL):
            try:
                self.prune(client)
            except Exception as e:
                print("WARNING: failed to prune thumbnails:", e)
