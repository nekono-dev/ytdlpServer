"""設定ファイル (config.toml) の読み込みと検査、書き込み、ひな形の作成。"""
from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

import winget

FILE_NAME = "config.toml"
TEMPLATE = r"""# ytdlp Server の設定。通知領域のアイコンのメニューの「設定」で変えられる。
# 直接書き換えたら保存し、同じメニューから「再起動」を選ぶ。
# パスは、一重引用符 ' で囲んで、C:\ などから始まる形で書く。先頭が # の行は説明で、読まれない。

# yt-dlp.exe、ffmpeg.exe、deno.exe の場所。例: 'C:\Tools\yt-dlp.exe'
# 空なら、ytdlp-server.exe と同じフォルダ、winget で入れた場所、PATH の通った場所の順に探す
yt_dlp = ''
ffmpeg = ''
deno = ''

# 動画の保存先のフォルダ。例: 'D:\Videos'。空なら、ytdlp-server.exe と同じ場所の download フォルダ
download_dir = ''

# サイトへのログインに使うブラウザの exe。空なら、Chrome、Edge の順に探す
browser = ''

# 画面を開くときのポート番号
port = 8080

# 画面を SSL (https) でも開けるようにするか。するなら true。スマートフォンで通知を受け取るときに使う
ssl = false
ssl_port = 8443

# 同時にダウンロードする数
max_downloads = 1

# 失敗したダウンロードを、続けて試す回数
retry_count = 5

# この PC を、IP アドレスと PC の名前のほかに呼ぶ名前。例: ['media.example.com']
allowed_hosts = []

# ytdlp Server の新しい版が出たら知らせるか。1 日 1 回、GitHub に問い合わせる。止めるなら false
check_updates = true

# winget で入れた yt-dlp などを、ダウンロードしていないときに自動で更新するか。するなら true
auto_update = false
"""
HOST = re.compile(r"[a-z0-9_-]{1,63}(\.[a-z0-9_-]{1,63})*\.?", re.IGNORECASE)
DOWNLOAD_NAME = "download"   # 保存先の指定が無いときに、アプリのフォルダに作る
YTDLP_MISSING = "yt-dlp.exe が見つかりません。設定画面でインストールしてください。"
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
    ssl: bool = False
    ssl_port: int = 8443
    max_downloads: int = 1
    retry_count: int = 5
    allowed_hosts: tuple[str, ...] = ()
    check_updates: bool = True
    auto_update: bool = False
    missing: tuple[str, ...] = ()   # 見つからなかった ffmpeg・deno のファイル名


NUMBERS = {"port": (1, 65535), "ssl_port": (1, 65535), "max_downloads": (1, 10), "retry_count": (1, 100)}
PATHS = ("yt_dlp", "download_dir", "ffmpeg", "deno", "browser")
# 設定ファイルに書いていないときの値
DEFAULTS = {"yt_dlp": "", "ffmpeg": "", "deno": "", "download_dir": "", "browser": "",
            "port": 8080, "ssl": False, "ssl_port": 8443, "max_downloads": 1, "retry_count": 5, "allowed_hosts": [],
            "check_updates": True, "auto_update": False}
TOOLS = {"yt_dlp": "yt-dlp", "ffmpeg": "ffmpeg", "deno": "deno"}   # 利用者が用意するもの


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


def find_tools(values: dict, app: Path) -> dict[str, str]:
    """使う exe の場所。書いてあればそれを、空なら探したものを返す。無ければ空文字。"""
    return {key: values.get(key) or find_tool(key, app) for key in TOOLS}


def find_tool(key: str, app: Path) -> str:
    """アプリのフォルダ、winget で入れた場所、PATH の順に探す。無ければ空文字。

    shutil.which は、Windows では作業中のフォルダを先に見るため使わない。
    """
    file = f"{TOOLS[key]}{winget.SUFFIX}"

    def inside(folders: list) -> str:
        found = (Path(str(folder).strip('"')) / file for folder in folders)
        return next((str(p) for p in found if p.is_absolute() and p.is_file()), "")
    return inside([app]) or winget.find(key) or inside(os.environ.get("PATH", "").split(os.pathsep))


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
        return "" if ok else "media.example.com のように、名前だけを書いてください。"
    if name in ("ssl", "check_updates", "auto_update"):
        return "" if isinstance(value, bool) else "true か false で書いてください。"
    return "知らない項目です。書き間違いがないか確かめてください。"


def problems(values: dict) -> dict[str, str]:
    """項目ごとの、誤りの理由。"""
    found = {name: reason for name, value in values.items() if (reason := _problem(name, value))}
    values = {**DEFAULTS, **values}
    if values["ssl"] is True and values["ssl_port"] == values["port"]:
        found.setdefault("ssl_port", "ポート番号と別の番号にしてください。")
    return found


def read_for_edit(path: Path) -> dict:
    """設定画面に出す値。読めないファイルや知らない項目は無視し、既定の値で補う。"""
    try:
        found = _read(path)
    except ConfigError as e:
        print("WARNING: could not read the settings:", e)
        found = {}
    return {name: found.get(name, default) for name, default in DEFAULTS.items()}


def _literal(value: object) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        # 一重引用符の中では \ をそのまま書ける。' を含むときだけ、二重引用符で書く
        return json.dumps(value, ensure_ascii=False) if "'" in value else f"'{value}'"
    if isinstance(value, list):
        return f"[{', '.join(map(_literal, value))}]"
    return str(value)


def _fill(text: str, values: dict) -> str:
    """変わった項目の行だけを書き換える。説明の行や、変わらない行は残す。"""
    now = {**DEFAULTS, **tomllib.loads(text)}
    for name, value in values.items():
        if now[name] == value:
            continue
        line = f"{name} = {_literal(value)}"
        text, count = re.subn(rf"(?m)^[ \t]*{name}[ \t]*=.*$", lambda _, new=line: new, text, count=1)
        if not count:
            text = f"{text.rstrip()}\n\n{line}\n"
    if {**DEFAULTS, **tomllib.loads(text)} != values:
        msg = "could not edit in place"
        raise ValueError(msg)
    return text


def save(path: Path, values: dict) -> None:
    """設定画面の値を書く。元のファイルを書き換えられないときは、写しを残して作り直す。"""
    try:
        old = path.read_bytes() if path.exists() else TEMPLATE.encode()
        try:
            text = _fill(old.decode("utf-8-sig").replace("\r\n", "\n"), values)
        except ValueError:   # 書き方の誤り、知らない項目、複数の行にまたがる値など
            path.with_name(f"{path.name}.bak").write_bytes(old)
            text = _fill(TEMPLATE, values)
        # 途中で止まっても壊れないよう、別の名前で書いてから置き換える
        new = path.with_name(f"{path.name}.new")
        new.write_text(text, encoding="utf-8", newline="\r\n")
        new.replace(path)
    except OSError as e:
        msg = f"{path} に書き込めません: {e.strerror}"
        raise ConfigError(msg) from e


def load(path: Path) -> Config:
    """読み込んで検査し、空の項目を補う。誤りがあれば、すべてをまとめて ConfigError にする。

    path のあるフォルダを、アプリのフォルダとして扱う。
    """
    app = path.parent
    values = {"yt_dlp": "", "download_dir": "", **_read(path)}
    errors = [f"{name}: {reason}" for name, reason in problems(values).items()]
    tools = find_tools(values, app)
    if not tools["yt_dlp"]:
        errors.append(f"yt_dlp: {YTDLP_MISSING}")
    if values["download_dir"] == "":
        folder = app / DOWNLOAD_NAME
        values["download_dir"] = str(folder)
        try:
            folder.mkdir(exist_ok=True)
        except OSError as e:
            errors.append(f"download_dir: {folder} を作れません: {e.strerror}")
    if errors:
        raise ConfigError("\n".join(errors))
    missing = tuple(f"{TOOLS[key]}.exe" for key, found in tools.items() if not found)
    for name in missing:
        print(f"WARNING: {name} was not found")
    values["allowed_hosts"] = tuple(values.get("allowed_hosts", ()))
    return Config(**{**values, **tools}, missing=missing)


def forget_tool(path: Path, key: str) -> None:
    """設定ファイルに書いた exe の場所を、空にする。書いていなければ何もしない。"""
    values = read_for_edit(path)
    if values[key]:
        save(path, {**values, key: ""})


ENVIRONMENT = {"yt_dlp": "YTDLP_PATH", "ffmpeg": "FFMPEG_PATH", "deno": "DENO_PATH"}


def relocate(path: Path, cmd: list[str]) -> list[str]:
    """yt-dlp のコマンドの中の exe の場所を、入れ替えなどで無くなっていれば、探し直したものに直す。"""
    old = {key: os.environ.get(name, "") for key, name in ENVIRONMENT.items()}
    if cmd[0] != old["yt_dlp"] or all(p and Path(p).exists() for p in old.values()):
        return cmd
    now = find_tools(read_for_edit(path), path.parent)
    changed = {}
    for key, before in old.items():
        if now[key] and not (before and Path(before).exists()):
            print(f"INFO: {TOOLS[key]} is now at:", now[key])
            os.environ[ENVIRONMENT[key]] = now[key]
            prefix = "deno:" if key == "deno" else ""
            changed[prefix + before] = prefix + now[key]
    return [changed.get(x, x) if x else x for x in cmd]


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
