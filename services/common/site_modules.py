"""サイトごとの処理 (モジュール)。JSON で書いた処理を検査し、yt-dlp に渡す URL とオプションに適用する。

api の解析と worker の実行で同じ規則を使う。書き方は docs/manual/download.md。
標準のモジュールは site_modules.json に、サイトの名前ごとに置く。
"""
from __future__ import annotations

import base64
import binascii
import json
import re
from pathlib import Path

from ytdlp_options import check_options

VERSION = 1
MAX_BYTES = 16 * 1024
URL = re.compile(r"(\s*(?:https?://)?)([^/?#\s]+)([^?#]*)(.*)", re.IGNORECASE | re.DOTALL)
HOST = re.compile(r"[a-z0-9_-]+(\.[a-z0-9_-]+)*")
NAME = re.compile(r"\{([a-z_]+)(\+?)\}")
# パスに書ける文字。空白・制御文字と、パスの区切りを越える ? # \ は使えない
PATH = re.compile(r"/[^\s\x00-\x1f\x7f?#\\]*")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class InvalidModuleError(ValueError):
    """モジュールの書き方の誤り。"""


# ---- 処理の種類。(値の検査, 適用) の組。足すときは、ここに 1 行を加える ----

def _check_set_path(value: object, names: set[str]) -> None:
    if not isinstance(value, str) or not PATH.fullmatch(value) or re.search(r"[{}]", NAME.sub("", value)):
        raise InvalidModuleError("set_path must be a path like /video/{rest}")
    if any(plus or name not in names for name, plus in NAME.findall(value)):
        raise InvalidModuleError("set_path uses a name that is not in path")


def _set_path(value: str, found: dict[str, str], path: str, options: list[str]) -> tuple[str, list[str]]:
    return NAME.sub(lambda m: found[m[1]], value), options


def _check_options(value: object, _names: set[str]) -> None:
    check_options(value)
    if any(CONTROL.search(word) for word in value):
        raise InvalidModuleError("options must not contain control characters")


def _add_options(value: list[str], _found: dict[str, str], path: str, options: list[str]) -> tuple[str, list[str]]:
    return path, [*options, *value]


ACTIONS = {
    "set_path": (_check_set_path, _set_path),
    "options": (_check_options, _add_options),
}


# ---- 検査 -------------------------------------------------------------------

def _check_path(value: object) -> set[str]:
    """パスの形を検査し、使われている名前を返す。"""
    if not isinstance(value, str) or not PATH.fullmatch(value):
        raise InvalidModuleError("path must be like /video/{rest+}")
    names: list[str] = []
    parts = value.split("/")
    for i, part in enumerate(parts):
        hit = NAME.fullmatch(part)
        if hit:
            names.append(hit[1])
            if hit[2] and i != len(parts) - 1:
                raise InvalidModuleError("path can have {name+} only at the end")
        elif "{" in part or "}" in part:
            raise InvalidModuleError("path must have {name} alone between slashes")
    if len(names) != len(set(names)):
        raise InvalidModuleError("path uses the same name twice")
    return set(names)


def _check_step(step: object) -> None:
    if not isinstance(step, dict):
        raise InvalidModuleError("must be an object")
    unknown = sorted(set(step) - {"hosts", "path", *ACTIONS})
    if unknown:
        raise InvalidModuleError(f"has an unknown item '{unknown[0]}'")
    hosts = step.get("hosts")
    if not isinstance(hosts, list) or not hosts or not all(
            isinstance(h, str) and HOST.fullmatch(h) for h in hosts):
        raise InvalidModuleError("hosts must be a list of lower-case host names")
    names = _check_path(step.get("path"))
    if not ACTIONS.keys() & step.keys():
        raise InvalidModuleError(f"needs one of: {', '.join(ACTIONS)}")
    for action, (check_value, _) in ACTIONS.items():
        if action in step:
            check_value(step[action], names)


def check(module: object) -> dict:
    """使えるモジュールならそのまま返す。誤りは InvalidModuleError。"""
    if not isinstance(module, dict):
        raise InvalidModuleError("module must be a JSON object.")
    unknown = sorted(set(module) - {"version", "steps"})
    if unknown:
        raise InvalidModuleError(f"module has an unknown item '{unknown[0]}'.")
    version = module.get("version")
    if type(version) is not int or version != VERSION:
        raise InvalidModuleError(f"module version must be {VERSION}.")
    if not isinstance(module.get("steps"), list):
        raise InvalidModuleError("module steps must be a list.")
    for i, step in enumerate(module["steps"], start=1):
        try:
            _check_step(step)
        except ValueError as e:
            raise InvalidModuleError(f"module step {i}: {e}") from None
    return module


def decode(raw: object) -> dict | None:
    """base64 にした JSON を読む。指定が無ければ None (標準のモジュールを使う)。"""
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str):
        raise InvalidModuleError("module must be a base64 string.")
    # base64 は 3 バイトを 4 文字にする。大きいものは、読む前に断る
    if len(raw) > (MAX_BYTES + 2) // 3 * 4:
        raise InvalidModuleError(f"module must be at most {MAX_BYTES} bytes.")
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        raise InvalidModuleError("module is not valid base64.") from None
    if len(data) > MAX_BYTES:
        raise InvalidModuleError(f"module must be at most {MAX_BYTES} bytes.")
    try:
        module = json.loads(data.decode("utf-8"))
    except json.JSONDecodeError as e:
        raise InvalidModuleError(f"module is not valid JSON (line {e.lineno}).") from None
    except (UnicodeDecodeError, RecursionError):
        raise InvalidModuleError("module is not valid JSON (line 1).") from None
    return check(module)


# ---- 適用 -------------------------------------------------------------------

STANDARD: dict[str, dict] = {
    name: check(module) for name, module in
    json.loads(Path(__file__).with_name("site_modules.json").read_text(encoding="utf-8")).items()}


def _match(pattern: str, path: str) -> dict[str, str] | None:
    """パスが形に合えば、名前ごとの中身。合わなければ None。"""
    wants = pattern.split("/")
    rest = NAME.fullmatch(wants[-1])
    parts = path.split("/", len(wants) - 1) if rest and rest[2] else path.split("/")
    if len(parts) != len(wants):
        return None
    found: dict[str, str] = {}
    for want, part in zip(wants, parts):
        hit = NAME.fullmatch(want)
        if hit and part:
            found[hit[1]] = part
        elif hit or want != part:
            return None
    return found


def apply(url: str, module: dict | None = None) -> tuple[str, list[str]]:
    """yt-dlp に渡す URL と、利用者のオプションの前に付けるオプション。module が None なら標準のものを使う。"""
    hit = URL.fullmatch(url or "")
    if not hit:
        return url, []
    head, netloc, path, tail = hit.groups()
    host = netloc.rsplit("@", 1)[-1].split(":", 1)[0].lower()
    options: list[str] = []
    for m in STANDARD.values() if module is None else [module]:
        for step in m["steps"]:
            found = _match(step["path"], path) if host in step["hosts"] else None
            if found is None:
                continue
            for action, (_, run) in ACTIONS.items():
                if action in step:
                    path, options = run(step[action], found, path, options)
    return head + netloc + path + tail, options
