"""設定ファイル (config.toml) の読み込みと検査、ひな形の作成。"""
from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

FILE_NAME = "config.toml"
TEMPLATE = r"""# ytdlp Server の設定。書き換えたら保存し、通知領域のアイコンのメニューから「再起動」を選ぶ。
# パスは、一重引用符 ' で囲んで、C:\ などから始まる形で書く。先頭が # の行は説明で、読まれない。

# yt-dlp.exe、ffmpeg.exe、deno.exe の場所。例: 'C:\Tools\yt-dlp.exe'
# 空なら、ytdlp-server.exe と同じフォルダ、PATH の通った場所の順に探す
yt_dlp = ''
ffmpeg = ''
deno = ''

# 動画の保存先のフォルダ。例: 'D:\Videos'。空なら、ytdlp-server.exe と同じ場所の download フォルダ
download_dir = ''

# サイトへのログインに使うブラウザの exe。空なら、Chrome、Edge の順に探す
browser = ''

# 画面を開くときのポート番号
port = 8080

# 同時にダウンロードする数
max_downloads = 1

# 失敗したダウンロードを、続けて試す回数
retry_count = 5

# この PC を、IP アドレスと PC の名前のほかに呼ぶ名前。例: ['media.example.com']
allowed_hosts = []
"""
HOST = re.compile(r"[a-z0-9_-]{1,63}(\.[a-z0-9_-]{1,63})*\.?", re.IGNORECASE)
DOWNLOAD_NAME = "download"   # 保存先の指定が無いときに、アプリのフォルダに作る
YTDLP_MISSING = ("yt-dlp.exe が見つかりません。ytdlp-server.exe と同じフォルダに置くか、"
                 f"{FILE_NAME} の yt_dlp に場所を書いてください。")
QUOTES = "パスは、一重引用符 ' で囲んで書いてください。"


class ConfigError(Exception):
    """設定の誤り。直す項目と理由を、1 行に 1 つずつ持つ。"""


@dataclass(frozen=True)
class Config:
    yt_dlp: str
    download_dir: str
    ffmpeg: str = ""
    deno: str = ""
    browser: str = ""
    port: int = 8080
    max_downloads: int = 1
    retry_count: int = 5
    allowed_hosts: tuple[str, ...] = ()


NUMBERS = {"port": (1, 65535), "max_downloads": (1, 10), "retry_count": (1, 100)}
PATHS = ("yt_dlp", "download_dir", "ffmpeg", "deno", "browser")


def create_template(path: Path) -> bool:
    """設定ファイルが無ければ、ひな形を作る。作ったら True。"""
    try:
        with path.open("x", encoding="utf-8", newline="\r\n") as f:
            f.write(TEMPLATE)
    except FileExistsError:
        return False
    except OSError as e:
        msg = f"{path} を作れません: {e.strerror}。アプリを、書き込めるフォルダに置いてください。"
        raise ConfigError(msg) from e
    return True


def find_tool(name: str, app: Path) -> str:
    """アプリのフォルダ、PATH の順に探す。無ければ空文字。

    shutil.which は、Windows では作業中のフォルダを先に見るため使わない。
    """
    file = f"{name}.exe" if os.name == "nt" else name
    for folder in (app, *os.environ.get("PATH", "").split(os.pathsep)):
        found = Path(str(folder).strip('"')) / file
        if found.is_absolute() and found.is_file():
            return str(found)
    return ""


def _read(path: Path) -> dict:
    try:
        # メモ帳などは、先頭に印 (BOM) を付けて保存することがある
        return tomllib.loads(path.read_bytes().decode("utf-8-sig"))
    except OSError as e:
        msg = f"{FILE_NAME} を開けません: {e.strerror}"
    except UnicodeDecodeError:
        msg = f"{FILE_NAME} の文字コードが違います。UTF-8 で保存してください。"
    except tomllib.TOMLDecodeError as e:
        msg = f"{FILE_NAME} の書き方に誤りがあります ({e})。{QUOTES}"
    raise ConfigError(msg)


def _path_problem(name: str, value: object) -> str:
    if not isinstance(value, str):
        return f"文字で書いてください。{QUOTES}"
    if not value:
        return ""
    if any(ord(c) < ord(" ") for c in value):   # 二重引用符で囲むと、\t などが別の文字に変わる
        return f"使えない文字が入っています。{QUOTES}"
    absolute = PureWindowsPath(value).is_absolute() if os.name == "nt" else Path(value).is_absolute()
    if not absolute:
        return f"C:\\ などから始まる形で書いてください: {value}"
    # 保存先は、NAS などが後からつながることがあるため、ここでは確かめない
    if name in ("yt_dlp", "browser") and not Path(value).is_file():
        return f"ファイルがありません: {value}"
    if name in ("ffmpeg", "deno") and not Path(value).exists():
        return f"ファイルがありません: {value}"
    return ""


def _problem(name: str, value: object) -> str:
    """誤りの理由。無ければ空文字。"""
    if name in PATHS:
        return _path_problem(name, value)
    if name in NUMBERS:
        low, high = NUMBERS[name]
        ok = isinstance(value, int) and not isinstance(value, bool) and low <= value <= high
        return "" if ok else f"{low} から {high} までの数で書いてください。"
    if name == "allowed_hosts":
        ok = isinstance(value, list) and all(isinstance(h, str) and HOST.fullmatch(h) for h in value)
        return "" if ok else "['media.example.com'] のように、名前だけを書いてください。"
    return "知らない項目です。書き間違いがないか確かめてください。"


def load(path: Path) -> Config:
    """読み込んで検査し、空の項目を補う。誤りがあれば、すべてをまとめて ConfigError にする。

    path のあるフォルダを、アプリのフォルダとして扱う。
    """
    app = path.parent
    values = {"yt_dlp": "", "download_dir": "", **_read(path)}
    problems = [f"{name}: {reason}" for name, value in values.items() if (reason := _problem(name, value))]
    if values["yt_dlp"] == "":
        values["yt_dlp"] = find_tool("yt-dlp", app)
        if not values["yt_dlp"]:
            problems.append(f"yt_dlp: {YTDLP_MISSING}")
    if values["download_dir"] == "":
        folder = app / DOWNLOAD_NAME
        values["download_dir"] = str(folder)
        try:
            folder.mkdir(exist_ok=True)
        except OSError as e:
            problems.append(f"download_dir: {folder} を作れません: {e.strerror}")
    if problems:
        raise ConfigError("\n".join(problems))
    for name in ("ffmpeg", "deno"):
        values[name] = values.get(name) or find_tool(name, app)
        if not values[name]:
            print(f"WARNING: {name} was not found")
    values["allowed_hosts"] = tuple(values.get("allowed_hosts", ()))
    return Config(**values)


def environment(config: Config, data: Path) -> dict[str, str]:
    """共用のモジュールが読む環境変数。モジュールを読み込む前に設定する。"""
    return {
        "YTDLP_PATH": config.yt_dlp,
        "DOWNLOAD_DIR": config.download_dir,
        "FFMPEG_PATH": config.ffmpeg,
        "DENO_PATH": config.deno,
        "BROWSER_PATH": config.browser,
        "WORKER_MAX": str(config.max_downloads),
        "RETRY_COUNT": str(config.retry_count),
        "YTDLP_DATA_DIR": str(data),
        "COOKIE_DIR": str(data / "cookies"),
        "SETTINGS_DIR": str(data / "settings"),
        "THUMBNAIL_DIR": str(data / "thumbnails"),
        "TLDEXTRACT_CACHE": str(data / "cache"),
    }
