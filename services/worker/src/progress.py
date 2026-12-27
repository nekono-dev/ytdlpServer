"""yt-dlp の進み具合を読み取り、記録する。

yt-dlp には、他の出力と区別できる印 (DL / PP) を付けた行を出させる。映像と音声の合成の割合は
yt-dlp からは出ないので、ffmpeg が書き出す処理済みの時間を、動画の長さで割って求める。
読み取りや記録に失敗しても、ダウンロードは続ける。
"""
from __future__ import annotations

import re
import shlex
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

INTERVAL = 1.0   # 記録を書く間隔の下限 (秒)
DOWNLOAD_TEMPLATE = (
    "download:DL %(progress.status)s %(progress.downloaded_bytes)s %(progress.total_bytes)s"
    " %(progress.total_bytes_estimate)s %(progress.speed)s %(progress.eta)s"
    " %(info.format_id)s %(info.vcodec)s %(info.duration)s %(info.acodec)s")
POSTPROCESS_TEMPLATE = "postprocess:PP %(progress.status)s %(progress.postprocessor)s"
OUT_TIME = re.compile(r"^out_time_us=(\d+)$", re.MULTILINE)


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None   # 値が無いときは NA


def _state(stage: str, percent: float | None = None, downloaded: float | None = None,
           speed: float | None = None, eta: float | None = None) -> dict:
    return {
        "stage": stage,
        "percent": None if percent is None else round(percent, 1),
        "downloaded": None if downloaded is None else int(downloaded),
        "speed": None if speed is None else int(speed),
        "eta": None if eta is None else int(eta),
    }


class Tracker:
    """report には、進み具合の項目 (API の progress) を最大で INTERVAL 秒に 1 回渡す。

    with の中でだけ report を呼ぶ。抜けた後は呼ばないので、呼び出し側は続けて状態を変えられる。
    """

    def __init__(self, report: Callable[[dict], None]) -> None:
        self._report = report
        self._lock = threading.Lock()
        self._latest: dict | None = None
        self._written: dict | None = None
        self._written_at = 0.0
        self._duration: float | None = None
        self._downloading = False
        self._finished = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._dir: tempfile.TemporaryDirectory | None = None
        self._merge_file: Path | None = None

    def args(self) -> list[str]:
        """yt-dlp に足す指定。"""
        result = ["--newline", "--progress",
                  "--progress-template", DOWNLOAD_TEMPLATE, "--progress-template", POSTPROCESS_TEMPLATE]
        if self._merge_file is not None:
            # yt-dlp は空白で分けて読む。Windows の \ が壊れないように / 区切りにして引用する
            path = shlex.quote(self._merge_file.as_posix())
            result += ["--ppa", f"Merger+ffmpeg_o:-progress {path} -stats_period 0.5"]
        return result

    def __enter__(self) -> Tracker:
        try:
            self._dir = tempfile.TemporaryDirectory(prefix="ytdlp-progress-", ignore_cleanup_errors=True)
            self._merge_file = Path(self._dir.name) / "merge.txt"
        except OSError as e:
            print("WARNING: cannot follow the merge progress:", e)
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._finished.set()
        self._thread.join()
        if self._dir is not None:
            self._dir.cleanup()

    def feed(self, line: str) -> bool:
        """yt-dlp の出力の 1 行。進み具合の行なら True (記録の output に残さない)。"""
        if not line.startswith(("DL ", "PP ")):
            return False
        parts = line.split()
        if parts[0] == "DL" and len(parts) == 11:
            self._download(*parts[1:])
        elif parts[0] == "PP" and len(parts) == 3:
            self._postprocess(parts[1], parts[2])
        return True

    def _download(self, status: str, downloaded: str, total: str, estimate: str, speed: str, eta: str,
                  _format_id: str, vcodec: str, duration: str, acodec: str) -> None:
        stage = "download"
        if vcodec == "none":
            stage = "audio"
        elif vcodec != "NA" and acodec == "none":
            stage = "video"
        done, size = _number(downloaded), _number(total) or _number(estimate)
        percent = None
        if status == "finished":
            percent = 100.0
        elif done is not None and size:
            percent = min(100.0, done * 100 / size)
        with self._lock:
            self._downloading = True
            self._duration = _number(duration) or self._duration
            self._latest = _state(stage, percent, done, _number(speed), _number(eta))

    def _postprocess(self, status: str, name: str) -> None:
        with self._lock:
            if not self._downloading:   # 取得の前の処理は、表示しない
                return
            if name == "Merger" and status == "started":
                self._latest = _state("merge")
            elif name == "Merger" or status == "started":
                self._latest = _state("finish")

    def _read_merge(self) -> None:
        if self._merge_file is None:
            return
        try:
            text = self._merge_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return   # ffmpeg がまだ書いていない
        times = OUT_TIME.findall(text)
        with self._lock:
            if not self._latest or self._latest["stage"] != "merge":
                return
            if "progress=end" in text:
                self._latest = _state("finish")
            elif times and self._duration:
                self._latest = _state("merge", min(99.0, int(times[-1]) / 1e6 * 100 / self._duration))

    def _loop(self) -> None:
        warned = False
        while not self._finished.wait(0.2):
            if time.monotonic() - self._written_at < INTERVAL:
                continue
            self._read_merge()
            with self._lock:
                latest = self._latest
            if latest == self._written:
                continue
            self._written_at = time.monotonic()
            try:
                self._report(latest)
                self._written = latest
            except Exception as e:  # noqa: BLE001 (記録できなくても、ダウンロードは続ける)
                if not warned:
                    print("WARNING: failed to record the progress:", e)
                    warned = True
