"""偽の yt-dlp。CI の Windows で PyInstaller により 1 つの exe (本物の yt-dlp.exe と同じ形) にして使う。

URL に含まれる語で動きを変える。受け取った引数などは、FAKE_LOG のファイルに 1 行ずつ残す。
"""
import ctypes
import json
import os
import shlex
import subprocess
import sys
import time

TITLE = "日本語の題名 😀"


def report_progress(args: list[str], url: str) -> None:
    """進み具合の行を出し、合成の時間を ffmpeg と同じようにファイルへ書く。URL に noduration があれば長さは NA。"""
    duration = "NA" if "noduration" in url else "60"
    pause = float(os.environ.get("FAKE_STEP", "0.5"))

    def emit(line: str) -> None:
        print(line, flush=True)
        time.sleep(pause)

    emit(f"DL downloading 500 1000 NA 2000.5 7 137 avc1 {duration} none")
    emit(f"DL downloading 300 NA 1200.0 100.0 9 140 none {duration} mp4a")
    emit("PP started Merger")
    if "--ppa" in args:
        option = args[args.index("--ppa") + 1].partition(":")[2]
        with open(shlex.split(option)[1], "w", encoding="utf-8") as f:
            f.write("out_time_us=N/A\nout_time_us=27000000\nprogress=continue\n")
            f.flush()
            time.sleep(pause * 3)
            f.write("out_time_us=60000000\nprogress=end\n")
        time.sleep(pause)
    emit("PP finished Merger")
    emit("PP started Metadata")


def main() -> None:
    args = sys.argv[1:]
    if args == ["--child"]:
        time.sleep(120)
        return
    sys.stdout.reconfigure(encoding="utf-8")
    if args[-1] == "--version":
        print("2026.10.26")
        return
    url = args[-1]
    console = bool(ctypes.windll.kernel32.GetConsoleWindow()) if sys.platform == "win32" else False
    with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"args": args, "console": console}) + "\n")
    if "hang" in url:   # ffmpeg のような、自分の子を起動して待つ
        subprocess.Popen([sys.executable, "--child"], stdout=sys.stdout, stderr=sys.stderr)
        print("started", flush=True)
        time.sleep(120)
    if "-j" in args:
        print(json.dumps({"id": "v1", "title": TITLE, "webpage_url": url}, ensure_ascii=False))
        return
    if "broken" in url:
        sys.stderr.buffer.write("ERROR: 壊れた文字 ".encode() + b"\xff\xfe\n")
        sys.exit(1)
    if "slowsave" in url and not os.environ.get("FAKE_FAST"):   # 保存に時間がかかる
        time.sleep(120)
    if "--progress-template" in args and "progress" in url:
        report_progress(args, url)
    path = args[args.index("-o") + 1].replace("%(ext)s", "mp4").replace("%%", "%")
    with open(path, "w", encoding="utf-8") as f:
        f.write("video")


if __name__ == "__main__":
    main()
