"""テスト用ヘルパ。同名のモジュール(main など)が衝突するため、
サービスごとに sys.modules を入れ替えて読み込む。"""
from __future__ import annotations

import importlib
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_NAMES = (
    "main", "api_app", "probe", "worker_run", "download", "login_app", "cookies", "session", "browser", "netscape",
    "jobs", "updater", "dispatcher", "dispatch", "backends", "ytdlp_options", "site_modules", "ytdlp_process", "store", "file_names", "files",
    "intakes", "job_status", "progress", "push", "push_events", "relogin", "site_settings", "thumbnails")


_COMMON = str(ROOT / "services" / "common")
sys.path.insert(0, _COMMON)
from local_store import LocalStore  # noqa: E402

sys.path.remove(_COMMON)


class FakeRedis(LocalStore):
    """メモリ上の LocalStore。本物の Redis と同じ動作になることは test_store.py で確かめる。

    中身は hashes・lists・strings で読める (写しなので、書き換えても反映されない)。
    """

    def __init__(self) -> None:
        super().__init__(":memory:")
        self.published: list[tuple[str, str]] = []

    @property
    def hashes(self) -> dict[str, dict[str, str]]:
        return self._all("hash")

    @property
    def lists(self) -> dict[str, list[str]]:
        return self._all("list")

    @property
    def strings(self) -> dict[str, str]:
        rows = self._query("SELECT key, value FROM entries WHERE kind = 'string'", ())
        return dict(rows)

    def _all(self, kind: str) -> dict:
        rows = self._query("SELECT key, value FROM entries WHERE kind = ?", (kind,))
        return {key: json.loads(value) for key, value in rows}

    def publish(self, channel: str, message: str) -> int:
        self.published.append((channel, message))
        return super().publish(channel, message)


def is_private(path: str | Path) -> bool:
    """所有者だけが読めるか。Windows には 0600 が無く、フォルダの権限で守るため、確かめない。"""
    return os.name == "nt" or Path(path).stat().st_mode & 0o777 == 0o600


_BODIES = {"api": "api_app", "worker": "worker_run", "browser": "login_app"}


def load_service(service_dir: str, cookie_dir: str | None = None,
                 fake_redis: FakeRedis | None = None, *, entry: bool = False,
                 extra: tuple[str, ...] = (), native: bool = False) -> object:
    """services/ 配下の api / worker / browser の本体を新規に読み込んで返す。

    entry なら、起動だけを受け持つ main モジュールを返す。extra は、一緒に読み込むモジュール。
    yt-dlp の起動は、Windows で実行しても Docker 版の動作にする。native なら、実行中の OS の動作にする
    (Windows での本物の起動は test_windows_ytdlp.py で確かめる)。この動作は、次に読み込むまで残る。
    """
    os.environ["COOKIE_DIR"] = cookie_dir or tempfile.mkdtemp(prefix="cookies-test-")
    os.environ["SETTINGS_DIR"] = tempfile.mkdtemp(prefix="settings-test-")
    os.environ["THUMBNAIL_DIR"] = tempfile.mkdtemp(prefix="thumbnails-test-")
    for n in _NAMES:
        sys.modules.pop(n, None)
    src = str(ROOT / "services" / service_dir / "src")
    common = str(ROOT / "services" / "common")  # 実行時はイメージ内で src と同じ場所に置かれる
    sys.path[:0] = [src, common]
    try:
        if not native:
            process = importlib.import_module("ytdlp_process")
            process.WINDOWS, process.AUTO_UPDATE = False, True
        body = importlib.import_module(_BODIES[service_dir])
        for name in extra:
            importlib.import_module(name)
        if service_dir == "browser":
            importlib.import_module("browser")   # 本体は読み込まない。テストが sys.modules から使う
        if hasattr(body, "redis_client"):
            body.redis_client = fake_redis or FakeRedis()
        return importlib.import_module("main") if entry else body
    finally:
        sys.path.remove(src)
        sys.path.remove(common)
