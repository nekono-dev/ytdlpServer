"""偽の yt-dlp。CI の Windows で PyInstaller により 1 つの exe (本物の yt-dlp.exe と同じ形) にして使う。

URL に含まれる語で動きを変える。受け取った引数などは、FAKE_LOG のファイルに 1 行ずつ残す。
"""
import ctypes
import json
import os
import subprocess
import sys
import time

TITLE = "日本語の題名 😀"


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
    path = args[args.index("-o") + 1].replace("%(ext)s", "mp4").replace("%%", "%")
    with open(path, "w", encoding="utf-8") as f:
        f.write("video")


if __name__ == "__main__":
    main()
