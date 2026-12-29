"""cookie プロファイル(セッション認証)の共通処理。

API・worker・browser が共有する正本。各アプリの Dockerfile が services/common/ をイメージへ
コピーする (アプリの src/ に複製を置かないこと)。

cookie は共有ボリューム(COOKIE_DIR)に <profile>.txt(Netscape 形式)で保管する。
yt-dlp は cookie ファイルへ書き戻すため、実行時は一時コピーを渡し、
変更があった場合のみ原子的にストアへ反映する。
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote, urlencode, urlsplit

import files

if TYPE_CHECKING:
    from collections.abc import Iterator

    from redis import Redis

COOKIE_DIR = Path(os.environ.get("COOKIE_DIR", "/cookies"))
BROWSER_UI_URL = os.environ.get("BROWSER_UI_URL", "").rstrip("/")
PROFILE_KEY_PREFIX = "ytdlp:auth:profile"
# プロファイルの定義: プリセット(リポジトリ同梱、このファイルと同じ場所)と、履歴(cookie ストア内)
PRESETS_FILE = Path(__file__).with_name("presets.json")
HISTORY_FILE_NAME = "profiles.json"
# ログインの記録 (ログイン日時、前回もった日数、通知済みの印)。cookie の中身は含めない。
# ログインを保存する browser は保存先へ接続していないため、cookie の隣に置く
META_FILE_NAME = "login-meta.json"
DEFAULT_LIFESPAN = 30 * 24 * 60 * 60   # 実績も期限も無い初回に、セッションの期限とみなす長さ
PROFILE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

MISSING_PREFIX = "login required: cookie profile not found"


class LoginRequiredError(RuntimeError):
    """yt-dlp がログイン(有効な cookie)を要求した場合の例外。"""


class ProfileNotFoundError(LoginRequiredError):
    """指定された cookie プロファイルのファイルが存在しない。"""


def validate_profile(name: object) -> str:
    if not isinstance(name, str) or not PROFILE_PATTERN.match(name):
        msg = "auth_profile must match [A-Za-z0-9_-]{1,64}"
        raise ValueError(msg)
    return name


def cookie_path(profile: str) -> Path:
    return COOKIE_DIR / f"{validate_profile(profile)}.txt"


def save_profile(profile: str, data: bytes) -> Path:
    """cookie を <profile>.txt へ保存する(0600、一時ファイル経由の置き換え)。

    読み手(yt-dlp を動かす API/Worker)に書きかけの内容を見せない。
    """
    dst = cookie_path(profile)
    files.write_private(dst, data)
    return dst


def mask_command(cmd: list[str]) -> list[str]:
    """ログ出力用に --cookies の値を伏せる。"""
    masked: list[str] = []
    hide = False
    for arg in cmd:
        masked.append("<cookies>" if hide else arg)
        hide = arg == "--cookies"
    return masked


def classify_login_required(text: str | None) -> bool:
    """yt-dlp のエラー出力がログイン要求かを判定する。

    文言はサイト/バージョンで変わるため部分一致で判定する。
    実測(niconico):
      cookie なし: "Sensitive content, login required. Use --cookies, ..."
      cookie 無効: "Invalid session, re-login required"
    """
    t = (text or "").lower()
    return (
        "login required" in t
        or "use --cookies-from-browser or --cookies for the authentication" in t
        or "sign in to confirm" in t
        or "cookies are no longer valid" in t
        or MISSING_PREFIX in t)


@contextlib.contextmanager
def cookie_file(profile: str | None) -> Iterator[str | None]:
    """profile の cookie を一時コピーして yt-dlp へ渡すパスを返す。

    終了時、yt-dlp が cookie を更新していればストアへ原子的に書き戻す。
    profile が None の場合は None を返すだけ。
    """
    if not profile:
        yield None
        return

    src = cookie_path(profile)
    try:
        original = src.read_bytes()
    except FileNotFoundError:
        msg = f"{MISSING_PREFIX}: {profile}"
        raise ProfileNotFoundError(msg) from None

    fd, tmp = tempfile.mkstemp(prefix="cookies-", suffix=".txt")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(original)
        yield tmp
        # 正常終了・yt-dlp 失敗のどちらでも、更新があれば反映する(下の finally)
    finally:
        try:
            updated = Path(tmp).read_bytes()
            if updated and updated != original:
                save_profile(profile, updated)
        except OSError as e:
            print("WARNING: Failed to write back cookies:", e)
        finally:
            Path(tmp).unlink(missing_ok=True)


# ---- ログインの記録 ------------------------------------------------------

def _load_meta() -> dict:
    try:
        data = json.loads((COOKIE_DIR / META_FILE_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        print("WARNING: failed to read login records:", e)
        return {}
    return data if isinstance(data, dict) else {}


def _save_meta(data: dict) -> None:
    files.write_private(COOKIE_DIR / META_FILE_NAME,
                        json.dumps(data, ensure_ascii=False, indent=2).encode())


def _update_meta(profile: str, **fields: object) -> dict:
    """記録 1 件を更新して返す。書けなければ、更新した内容だけを返す (通知を止めない)。"""
    validate_profile(profile)
    data = _load_meta()
    entry = {**(data.get(profile) if isinstance(data.get(profile), dict) else {}), **fields}
    data[profile] = entry
    try:
        _save_meta(data)
    except OSError as e:
        print("WARNING: Failed to record login state:", e)
    return entry


def login_record(profile: str) -> dict:
    """ログインの記録。記録が無ければ、cookie ファイルの更新時刻を前回ログイン日時として残す。

    yt-dlp の書き戻しでファイルの更新時刻は新しくなるため、初めて観測した時刻を
    固定し、以後は動かさない。cookie が無ければ空。
    """
    validate_profile(profile)
    entry = _load_meta().get(profile)
    entry = entry if isinstance(entry, dict) else {}
    if not entry.get("login_at"):
        try:
            mtime = cookie_path(profile).stat().st_mtime
        except OSError:
            return entry
        entry = _update_meta(profile, login_at=mtime)
    return entry


def record_login(profile: str, at: float | None = None) -> dict:
    """ログインを保存したことを記録する。通知済みの印は消え、次回分が数え直される。

    前回もった日数 (lifespan) は適応型の推定に使うため残す。
    """
    entry = login_record(profile) if at is None else {}
    return _update_meta(profile, login_at=at or time.time(),
                        notified_login_at=0, failure_notified_login_at=0,
                        **({"lifespan": entry["lifespan"]} if entry.get("lifespan") else {}))


def cookie_expires_at(profile: str) -> float | None:
    """期限が最も遅い cookie の期限 (epoch 秒)。セッション cookie (期限 0) は除く。

    cookie の期限はセッションの期限とみなす。読めなければ None。
    """
    try:
        lines = cookie_path(profile).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    latest = 0.0
    for line in lines:
        if not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) < 7:
            continue
        try:
            expires = float(fields[4])
        except ValueError:
            continue
        latest = max(latest, expires)
    return latest or None


def session_expires_at(profile: str) -> float | None:
    """セッションの期限の推定。

    期限が最も遅い cookie の期限と、前回もった日数からの推定 (適応型) の両方を見て、
    早いほうを使う。どちらも無い初回は、ログインから 30 日を期限とみなす。
    ログインの記録が無ければ None。
    """
    entry = login_record(profile)
    login_at = float(entry.get("login_at") or 0)
    if not login_at:
        return None
    candidates = []
    if (expires := cookie_expires_at(profile)) is not None:
        candidates.append(expires)
    if entry.get("lifespan"):
        candidates.append(login_at + float(entry["lifespan"]))
    return min(candidates) if candidates else login_at + DEFAULT_LIFESPAN


def relogin_required(profile: str) -> bool:
    """事前通知を送った後、まだログインし直していないか。"""
    entry = login_record(profile)
    return bool(entry.get("login_at")) and entry.get("notified_login_at") == entry.get("login_at")


def mark_notified(profile: str) -> None:
    """事前通知を送ったことを記録する。同じログインでは繰り返さない。"""
    entry = login_record(profile)
    if entry.get("login_at"):
        _update_meta(profile, notified_login_at=entry["login_at"])


def claim_failure_notice(profile: str) -> bool:
    """ログイン失敗の通知を送ってよいか。同じログインでは 1 度だけ True。"""
    entry = login_record(profile)
    if not entry.get("login_at"):
        return True
    if entry.get("failure_notified_login_at") == entry["login_at"]:
        return False
    _update_meta(profile, failure_notified_login_at=entry["login_at"])
    return True


def _profile_key(profile: str) -> str:
    return f"{PROFILE_KEY_PREFIX}:{profile}"


def profile_state(client: Redis | None, profile: str) -> str:
    """`missing` / `expired` / `valid` を返す。

    expired は Redis の失効記録より新しい cookie ファイルが置かれるまで続く
    (cookie を入れ直せば自動で valid に戻る)。
    """
    try:
        mtime = cookie_path(profile).stat().st_mtime
    except FileNotFoundError:
        return "missing"
    if client is not None:
        try:
            data = client.hgetall(_profile_key(profile)) or {}
            expired_at = float(data.get("expired_at", 0))
            if data.get("status") == "expired" and expired_at >= mtime:
                return "expired"
        except Exception as e:
            print("WARNING: Failed to read profile state:", e)
    return "valid"


def mark_expired(client: Redis | None, profile: str) -> None:
    # 適応型の推定のため、そのログインが何日もったかを記録する (同じログインで 2 度は記録しない)
    entry = login_record(profile)
    if entry.get("login_at") and entry.get("expired_login_at") != entry["login_at"]:
        lifespan = time.time() - float(entry["login_at"])
        # ログイン直後の失敗 (設定の誤りなど) で、前回もった日数を上書きしない
        if lifespan >= 24 * 60 * 60:
            _update_meta(profile, lifespan=lifespan, expired_login_at=entry["login_at"])
    if client is None:
        return
    now = time.time()
    # Windows の時計は刻みが粗く、直前に書き戻した cookie ファイルより前の時刻になることがある
    with contextlib.suppress(OSError):
        now = max(now, cookie_path(profile).stat().st_mtime)
    try:
        client.hset(_profile_key(profile), mapping={"status": "expired", "expired_at": str(now)})
    except Exception as e:
        print("WARNING: Failed to mark profile expired:", e)


def list_profiles(client: Redis | None) -> list[dict]:
    """プロファイル名・状態・更新時刻の一覧(cookie の中身は含めない)。"""
    if not COOKIE_DIR.is_dir():
        return []
    results: list[dict] = []
    entries = {e["name"]: e for e in profile_entries()}
    for path in sorted(COOKIE_DIR.glob("*.txt")):
        name = path.stem
        if not PROFILE_PATTERN.match(name):
            continue
        entry = entries.get(name)
        results.append({
            "profile": name,
            "label": entry["label"] if entry else name,
            "domains": entry["domains"] if entry else [],
            "status": profile_state(client, name),
            "updated_at": path.stat().st_mtime,
            "login_at": login_record(name).get("login_at"),
            "session_expires_at": session_expires_at(name),
            "relogin_required": relogin_required(name),
            "login_url": login_url(name),
        })
    return results


def login_url(profile: str | None, url: str | None = None) -> str | None:
    """再ログイン用画面の URL。BROWSER_UI_URL が未設定なら None。

    profile があれば入力済みにする。url があれば、その origin を開始 URL にする。
    """
    if not BROWSER_UI_URL:
        return None
    params: dict[str, str] = {}
    if profile:
        params["profile"] = profile
    parts = urlsplit(url or "")
    if parts.scheme in ("http", "https") and parts.netloc:
        params["start_url"] = f"{parts.scheme}://{parts.netloc}/"
    query = urlencode(params, quote_via=quote)
    return f"{BROWSER_UI_URL}/?{query}" if query else f"{BROWSER_UI_URL}/"


# ---- プロファイルの定義(プリセット・履歴) ----------------------------------

def _entry(raw: object, *, preset: bool) -> dict | None:
    """定義 1 件を検証して正規化する。不正なものは None。"""
    if not isinstance(raw, dict):
        return None
    name = raw.get("name")
    start_url, domains = raw.get("start_url"), raw.get("domains")
    if not isinstance(name, str) or not PROFILE_PATTERN.match(name):
        return None
    if not isinstance(start_url, str) or urlsplit(start_url).scheme not in (
            "http", "https"):
        return None
    if not isinstance(domains, list) or not domains or not all(
            isinstance(d, str) and d for d in domains):
        return None
    label = raw.get("label") if isinstance(raw.get("label"), str) else name
    return {"name": name, "label": label, "start_url": start_url,
            "domains": [d.lower().lstrip(".") for d in domains], "preset": preset}


def _read_entries(path: Path, *, preset: bool) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        print("WARNING: failed to read profile definitions:", path, e)
        return []
    items = data.get("profiles" if not preset else "presets", []) if isinstance(
        data, dict) else []
    return [e for e in (_entry(x, preset=preset) for x in items) if e]


def load_presets() -> list[dict]:
    return _read_entries(PRESETS_FILE, preset=True)


def load_history() -> list[dict]:
    return _read_entries(COOKIE_DIR / HISTORY_FILE_NAME, preset=False)


def profile_entries() -> list[dict]:
    """プリセット(定義順)→ 履歴(追加順)。履歴のうちプリセットと同名のものは除く。"""
    presets = load_presets()
    names = {e["name"] for e in presets}
    return presets + [e for e in load_history() if e["name"] not in names]


def find_entry(name: object) -> dict | None:
    return next((e for e in profile_entries() if e["name"] == name), None)


def host_matches(host: str, domains: list[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith(f".{d}") for d in domains)


def resolve_profile(url: str | None) -> str | None:
    """URL のサイトに対応するプロファイル名。無ければ None。"""
    host = urlsplit(url or "").hostname
    if not host:
        return None
    return next((e["name"] for e in profile_entries()
                 if host_matches(host, e["domains"])), None)


def _write_history(entries: list[dict]) -> None:
    data = {"profiles": [
        {k: e[k] for k in ("name", "label", "start_url", "domains")}
        for e in entries]}
    files.write_private(
        COOKIE_DIR / HISTORY_FILE_NAME, json.dumps(data, ensure_ascii=False, indent=2).encode())


def add_history(name: str, start_url: str, domains: list[str]) -> dict:
    """新しいサイトの定義を履歴に追加する。同名の定義があれば ValueError。"""
    entry = _entry({"name": name, "label": name, "start_url": start_url,
                    "domains": domains}, preset=False)
    if not entry:
        msg = "invalid profile definition"
        raise ValueError(msg)
    if find_entry(name):
        msg = f"profile '{name}' already exists"
        raise ValueError(msg)
    _write_history([*load_history(), entry])
    return entry


def remove_history(name: str) -> None:
    """履歴を削除し、その cookie も削除する。

    プリセットは ValueError、履歴に無ければ KeyError。
    """
    if any(e["name"] == name for e in load_presets()):
        msg = "preset profiles cannot be removed"
        raise ValueError(msg)
    history = load_history()
    if not any(e["name"] == name for e in history):
        raise KeyError(name)
    _write_history([e for e in history if e["name"] != name])
    cookie_path(name).unlink(missing_ok=True)
    data = _load_meta()
    if data.pop(name, None) is not None:
        with contextlib.suppress(OSError):
            _save_meta(data)
