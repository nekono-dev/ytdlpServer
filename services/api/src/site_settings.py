"""サイトごとの設定と既定の設定 (操作画面が読み、/download に入れて送る)。

settings/sites.json に保存し、api だけが書く。/download や /schedule を直接呼ばれたときには適用しない。
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import cookies
import site_modules
import files

if TYPE_CHECKING:
    from redis import Redis

SETTINGS_DIR = Path(os.environ.get("SETTINGS_DIR", "/settings"))
FILE_NAME = "sites.json"
# どのサイトにも使う規定値。空の項目はこの値になる (保存済みの空欄も含む)
INITIAL = {"options": "--format bv*+ba/best --merge-output-format mp4", "savedir": "", "namefield": "%(title)s [%(id)s]"}
HOST_PATTERN = re.compile(r"[a-z0-9_-]{1,63}(\.[a-z0-9_-]{1,63})*")

_lock = threading.Lock()


def _load() -> dict:
    """保存した内容。無ければ空。読めない場合は例外 (空とみなして上書きすると、設定が失われるため)。"""
    try:
        data = json.loads((SETTINGS_DIR / FILE_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    return {"default": data.get("default", {}), "sites": data.get("sites", {})}


def _save(data: dict) -> None:
    """書きかけの内容が残らないよう、一時ファイルから置き換える。オプションにパスワードを含みうるため 0600。"""
    files.write_private(SETTINGS_DIR / FILE_NAME, json.dumps(data, ensure_ascii=False, indent=2).encode())


def parse_domains(raw: object) -> list[str]:
    """ドメインの一覧を検査して、小文字・重複無しに揃える。誤りは ValueError。"""
    if not isinstance(raw, list) or not raw or not all(isinstance(d, str) for d in raw):
        msg = "domains must be a non-empty list of host names."
        raise ValueError(msg)
    result = []
    for d in raw:
        host = d.strip().lower().strip(".")
        try:
            # 日本語などのドメインは、URL を解釈した後の形 (xn--...) に揃える
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            host = ""
        if not HOST_PATTERN.fullmatch(host):
            msg = f"Domain '{d}' is not a host name. Write it like example.com."
            raise ValueError(msg)
        result.append(host)
    return list(dict.fromkeys(result))


def _filled(setting: dict) -> dict:
    """空の項目を規定値で埋めた設定。"""
    return {k: setting.get(k) or v for k, v in INITIAL.items()}


def list_all(client: Redis | None) -> dict:
    """規定値、既定の設定と、全サイト (プリセット → ログインで追加 → 設定で追加) の一覧。"""
    saved = _load()
    entries = {e["name"]: e for e in cookies.profile_entries()}
    sites = []
    for name in dict.fromkeys([*entries, *saved["sites"]]):
        entry, setting = entries.get(name, {}), saved["sites"].get(name, {})
        try:
            updated_at: float | None = cookies.cookie_path(name).stat().st_mtime
        except OSError:
            updated_at = None
        sites.append({
            "name": name,
            "label": entry.get("label", name),
            "domains": setting.get("domains") or entry.get("domains", []),
            **_filled(setting),
            "module": setting.get("module") or site_modules.STANDARD.get(name),
            "standard_module": site_modules.STANDARD.get(name),
            "preset": entry.get("preset", False),
            "login": cookies.profile_state(client, name),
            "login_at": cookies.login_record(name).get("login_at") if updated_at else None,
            "relogin_required": bool(updated_at) and cookies.relogin_required(name),
            "updated_at": updated_at,
            "start_url": entry.get("start_url"),
        })
    return {"initial": INITIAL, "default": {**_filled(saved["default"]), "module": saved["default"].get("module")},
            "sites": sites}


def save_default(setting: dict) -> None:
    with _lock:
        data = _load()
        data["default"] = setting
        _save(data)


def save_site(name: str, setting: dict) -> None:
    """サイトの設定を保存する。無ければ追加する。"""
    # 標準のままなら写しを残さない。後の版で標準が変わったときに、新しいものを使うため
    if setting.get("module") == site_modules.STANDARD.get(name):
        setting = {k: v for k, v in setting.items() if k != "module"}
    with _lock:
        data = _load()
        data["sites"][name] = setting
        _save(data)


def remove_site(name: str) -> None:
    """設定を消す。最初からあるサイトは ValueError、設定が無ければ KeyError。"""
    if any(e["name"] == name for e in cookies.load_presets()):
        msg = "preset sites cannot be removed."
        raise ValueError(msg)
    with _lock:
        data = _load()
        del data["sites"][name]
        _save(data)
