"""yt-dlp の起動と停止 (API の解析と worker の実行で同じものを使う)。

Docker 版は、イメージに入れた yt-dlp を /etc/yt-dlp.conf の設定で動かす。
Windows 版は、利用者が用意した yt-dlp.exe を使い、設定ファイルを読ませずに必要な指定を渡す。
"""
from __future__ import annotations

import os
import signal
import subprocess
import threading
from contextlib import nullcontext
from typing import TYPE_CHECKING

from ytdlp_options import with_youtube_defaults

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager
    from typing import IO

WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000
# yt-dlp を自動で更新するか。Windows 版の yt-dlp は利用者が管理する
AUTO_UPDATE = not WINDOWS
# 状況の一覧にそのまま出る文。英語の対訳は services/web/src/en.js
NOT_FOUND = "ERROR: yt-dlp が見つかりません。置き場所を確かめてください。"


def command(args: list[str], options: list[str], tail: list[str]) -> list[str]:
    """yt-dlp のコマンド。args と tail は呼び出し側の指定、options は利用者の指定。"""
    if not WINDOWS:
        return ["yt-dlp", *args, *with_youtube_defaults(options), *tail]
    head = [os.environ["YTDLP_PATH"], "--ignore-config", "--encoding", "utf-8"]
    if ffmpeg := os.environ.get("FFMPEG_PATH"):
        head += ["--ffmpeg-location", ffmpeg]
    if deno := os.environ.get("DENO_PATH"):
        head += ["--js-runtimes", f"deno:{deno}"]
    # PO Token の発行元が無いので、mweb は補わない
    return [*head, *args, *options, *tail]


def _same(cmd: list[str]) -> list[str]:
    return cmd


# 起動の直前に、コマンドの中の場所を今のものに直す。Windows 版が、入れ替えで場所が変わったときのために差し替える
relocate: Callable[[list[str]], list[str]] = _same


def exclusive() -> AbstractContextManager[object]:
    """yt-dlp などの起動と入れ替えを、重ねずに行う。Docker 版は版ごとのフォルダを切り替えるため、要らない。"""
    if not WINDOWS:
        return nullcontext()
    import exe_lock  # noqa: PLC0415 (services/windows/src。Windows でしか読み込めない)
    return exe_lock.exclusive()


def start(cmd: list[str]) -> subprocess.Popen:
    """起動する。出力は文字列で受け取る。"""
    if not WINDOWS:
        return subprocess.Popen(  # noqa: S603
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    from winjob import Job  # noqa: PLC0415 (services/windows/src。Windows でしか読み込めない)
    # yt-dlp.exe は自分の子を起動する。まとめて止められるよう、組に入れる
    job = Job()
    try:
        with exclusive():   # 入れ替えの途中なら、終わるまで待つ
            proc = job.popen(
                relocate(cmd), stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                creationflags=CREATE_NO_WINDOW)
    except BaseException:
        job.stop()
        raise
    proc.job = job
    return proc


def _read_lines(proc: subprocess.Popen, on_line: Callable[[str], bool]) -> tuple[str, str]:
    """1 行ずつ読みながら終わるまで待つ。on_line が True を返した行は、戻り値に含めない。"""
    def read(stream: IO[str], kept: list[str]) -> None:
        for line in stream:
            if not on_line(line):
                kept.append(line)

    out: list[str] = []
    err: list[str] = []
    # 片方だけを読むと、もう片方が詰まって yt-dlp が止まるため、別々に読み続ける
    errors = threading.Thread(target=read, args=(proc.stderr, err))
    errors.start()
    try:
        read(proc.stdout, out)
    finally:
        errors.join()
    proc.wait()
    return "".join(out), "".join(err)


def communicate(proc: subprocess.Popen, on_line: Callable[[str], bool] | None = None) -> tuple[str, str]:
    """終わるまで待ち、標準出力と標準エラー出力を返す。"""
    try:
        return proc.communicate() if on_line is None else _read_lines(proc, on_line)
    finally:
        if WINDOWS:
            proc.job.stop()


def run(cmd: list[str]) -> str:
    """終わるまで待ち、標準出力を返す。失敗したら subprocess.CalledProcessError。"""
    with start(cmd) as proc:
        try:
            stdout, stderr = communicate(proc)
        except BaseException:
            proc.kill()
            raise
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd, stdout, stderr)
    return stdout or ""


def stop(proc: subprocess.Popen, grace: float) -> None:
    """止める。grace 秒待っても終わらなければ、強制的に止める。"""
    if proc.poll() is not None:
        return
    if WINDOWS:
        print("INFO: Stopping yt-dlp due to stop request")
        proc.job.stop()   # 途中のファイルは残り、次の実行で続きから取得する
        return
    print("INFO: Stopping yt-dlp (SIGTERM) due to stop request")
    proc.send_signal(signal.SIGTERM)
    try:
        proc.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        print("WARNING: yt-dlp did not stop in time; killing")
        proc.kill()
