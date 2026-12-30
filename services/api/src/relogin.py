"""セッション更新の事前通知。サイトごとの設定と、期限が近づいたかの確認。

判定と送信は api 側に置くため、Docker 版と Windows 版で共通になる。
設定は settings/relogin.json に保存し、api だけが書く。
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import cookies
import files
import push_events

if TYPE_CHECKING:
    from redis import Redis

SETTINGS_DIR = Path(os.environ.get("SETTINGS_DIR", "/settings"))
FILE_NAME = "relogin.json"
DEFAULT = {"enabled": True, "days_before": 3, "time": "09:00"}
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
CHECK_INTERVAL = 60   # 確認の間隔 (秒)。通知する時刻を過ぎたら、次の確認で知らせる

_lock = threading.Lock()
_last_check = 0.0


def _load() -> dict:
    try:
        data = json.loads((SETTINGS_DIR / FILE_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    files.write_private(SETTINGS_DIR / FILE_NAME,
                        json.dumps(data, ensure_ascii=False, indent=2).encode())


def parse_setting(form: object) -> dict:
    """設定を検査して保存する形に揃える。誤りは ValueError。"""
    if not isinstance(form, dict):
        msg = "setting must be an object."
        raise ValueError(msg)
    enabled = form.get("enabled", DEFAULT["enabled"])
    days = form.get("days_before", DEFAULT["days_before"])
    at = form.get("time", DEFAULT["time"])
    if not isinstance(enabled, bool):
        msg = "enabled must be true or false."
        raise ValueError(msg)
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 7:
        msg = "days_before must be an integer from 1 to 7."
        raise ValueError(msg)
    if not isinstance(at, str) or not TIME_PATTERN.match(at):
        msg = "time must be HH:MM."
        raise ValueError(msg)
    return {"enabled": enabled, "days_before": days, "time": at}


def setting_of(name: str, saved: dict | None = None) -> dict:
    """サイトの設定。保存が無ければ既定値。"""
    raw = (saved if saved is not None else _load()).get(name)
    try:
        return parse_setting(raw) if isinstance(raw, dict) else dict(DEFAULT)
    except ValueError:
        return dict(DEFAULT)


def list_settings(sites: list[dict]) -> list[dict]:
    saved = _load()
    return [{"name": s["name"], "label": s["label"], **setting_of(s["name"], saved)}
            for s in sites]


def save_setting(name: str, setting: dict) -> dict:
    cookies.validate_profile(name)
    setting = parse_setting(setting)
    with _lock:
        data = _load()
        data[name] = setting
        _save(data)
    return setting


def notify_at(expires_at: float, setting: dict) -> float:
    """知らせる時刻。「期限の日付 − 指定日数」の指定時刻 (サーバのローカル時刻)。"""
    hour, minute = (int(part) for part in setting["time"].split(":"))
    day = datetime.fromtimestamp(expires_at).astimezone().date() - timedelta(days=setting["days_before"])
    return datetime(day.year, day.month, day.day, hour, minute).astimezone().timestamp()


def _texts(label: str, login_at: float) -> dict[str, str]:
    day = datetime.fromtimestamp(login_at).astimezone()
    return {
        "ja": (f"{label}: 前回のログインから時間が経っています。"
               f"セッションを更新してください（前回ログイン: {day:%Y/%m/%d}）"),
        "en": (f"{label}: It has been a while since your last login. "
               f"Please refresh the session (last login: {day:%Y/%m/%d})"),
    }


def check(client: Redis, now: float | None = None) -> list[str]:
    """期限が近づいたサイトへ 1 度だけ知らせる。知らせたプロファイル名を返す。"""
    now = time.time() if now is None else now
    saved = _load()
    notified = []
    for entry in cookies.profile_entries():
        name = entry["name"]
        setting = setting_of(name, saved)
        if not setting["enabled"]:
            continue
        if cookies.profile_state(client, name) != "valid":
            continue   # 未保存・失効中は対象外
        if cookies.relogin_required(name):
            continue   # 既に知らせた。繰り返さない
        expires_at = cookies.session_expires_at(name)
        if expires_at is None or now < notify_at(expires_at, setting):
            continue
        record = cookies.login_record(name)
        texts = _texts(entry["label"], float(record.get("login_at") or now))
        push_events.add(client, "relogin", texts["ja"], "", profile=name, texts=texts)
        cookies.mark_notified(name)
        notified.append(name)
    return notified


def check_periodically(client: Redis) -> None:
    """通知の送信スレッドから呼ぶ。CHECK_INTERVAL ごとに 1 回だけ確認する。"""
    global _last_check
    now = time.time()
    if now - _last_check < CHECK_INTERVAL:
        return
    _last_check = now
    try:
        check(client, now)
    except Exception as e:  # noqa: BLE001 (確認の失敗は、通知の送信を止めない)
        print("WARNING: relogin check:", e)
