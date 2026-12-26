"""yt-dlp の起動と停止 (API の解析と worker の実行で同じものを使う)。

Docker 版は、イメージに入れた yt-dlp を /etc/yt-dlp.conf の設定で動かす。
Windows 版は、利用者が用意した yt-dlp.exe を使い、設定ファイルを読ませずに必要な指定を渡す。
"""
from __future__ import annotations

import os
import signal
import subprocess

from ytdlp_options import with_youtube_defaults

WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000
# yt-dlp を自動で更新するか。Windows 版の yt-dlp は利用者が管理する
AUTO_UPDATE = not WINDOWS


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


def start(cmd: list[str]) -> subprocess.Popen:
    """起動する。出力は文字列で受け取る。"""
    extra = {} if not WINDOWS else {
        "stdin": subprocess.DEVNULL, "encoding": "utf-8", "errors": "replace",
        "creationflags": CREATE_NO_WINDOW}
    return subprocess.Popen(  # noqa: S603
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **extra)


def run(cmd: list[str]) -> str:
    """終わるまで待ち、標準出力を返す。失敗したら subprocess.CalledProcessError。"""
    with start(cmd) as proc:
        try:
            stdout, stderr = proc.communicate()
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
    print("INFO: Stopping yt-dlp (SIGTERM) due to stop request")
    proc.send_signal(signal.SIGTERM)
    try:
        proc.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        print("WARNING: yt-dlp did not stop in time; killing")
        proc.kill()
