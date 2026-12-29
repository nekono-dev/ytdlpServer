"""端末への通知 (Web Push)。端末の登録と、列に積まれた出来事の送信。

暗号化は RFC 8291 (aes128gcm)、送信元の証明は RFC 8292 (VAPID)。
キー:
  ytdlp:push:subs:<ハッシュ>  hash  登録した端末 (期限なし)
  ytdlp:push:events          list  通知する出来事 (push_events.py)
  ytdlp:push:history         list  通知の履歴 (push_events.py)
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

import files
import push_events
import relogin

if TYPE_CHECKING:
    from redis import Redis

SETTINGS_DIR = Path(os.environ.get("SETTINGS_DIR", "/settings"))
KEY_FILE = "push-key.pem"   # 送信元を示す鍵。作り直すと、全端末で登録し直しになる
PREFIX = "ytdlp:push:subs"
# 対応するブラウザの通知の配信先。ほかの宛先には通信しない (LAN の中への踏み台にさせない)
HOSTS = ("fcm.googleapis.com", "android.googleapis.com")
HOST_SUFFIXES = (".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")
MAX_ENDPOINT = 2000
# 配信先が、送信元の連絡先を示すことを求める
SUBJECT = "mailto:notify@example.com"
RECORD_SIZE = 4096
MAX_TEXT = 200
TIMEOUT = 10
INTERVAL = 2
MAX_DELAY = 3600
CHOICES = ("completed", "failed", "relogin")   # 端末ごとに選べる通知の種類。login は failed に含める
MESSAGES = {
    "ja": {"completed": "ダウンロードが完了しました", "failed": "ダウンロードに失敗しました", "login": "ログインが必要です", "relogin": "セッションを更新してください"},
    "en": {"completed": "Download complete", "failed": "Download failed", "login": "Login required", "relogin": "Please refresh the session"},
}

_key_lock = threading.Lock()


class SubscriptionError(ValueError):
    """登録できない内容。"""


def encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# ---- 鍵と暗号化 ----------------------------------------------------------

def private_key() -> ec.EllipticCurvePrivateKey:
    """送信元を示す鍵。無ければ作って置く。"""
    path = SETTINGS_DIR / KEY_FILE
    with _key_lock:
        try:
            return serialization.load_pem_private_key(path.read_bytes(), None)
        except FileNotFoundError:
            key = ec.generate_private_key(ec.SECP256R1())
            files.write_private(path, key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            return key


def public_bytes(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _hkdf(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def encrypt(plaintext: bytes, receiver: bytes, auth: bytes,
            sender: ec.EllipticCurvePrivateKey | None = None, salt: bytes | None = None) -> bytes:
    """端末の公開鍵 receiver と秘密 auth で暗号化する (RFC 8291)。sender と salt は、テストだけが指定する。"""
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    sent = public_bytes(sender)
    shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), receiver))
    secret = _hkdf(auth, shared, b"WebPush: info\0" + receiver + sent, 32)
    key = _hkdf(salt, secret, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _hkdf(salt, secret, b"Content-Encoding: nonce\0", 12)
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(sent)]) + sent
    return header + AESGCM(key).encrypt(nonce, plaintext + b"\2", None)


def authorization(endpoint: str, key: ec.EllipticCurvePrivateKey) -> str:
    """送信元を証明する Authorization ヘッダ (RFC 8292)。"""
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": SUBJECT}
    signed = ".".join(encode(json.dumps(v, separators=(",", ":")).encode())
                      for v in ({"typ": "JWT", "alg": "ES256"}, claims))
    r, s = utils.decode_dss_signature(key.sign(signed.encode(), ec.ECDSA(hashes.SHA256())))
    token = f"{signed}.{encode(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={token}, k={encode(public_bytes(key))}"


# ---- 端末の登録 ----------------------------------------------------------

def check_endpoint(endpoint: object) -> str:
    if not isinstance(endpoint, str) or len(endpoint) > MAX_ENDPOINT or any(c <= " " or c == "\\" for c in endpoint):
        msg = "invalid endpoint."
        raise SubscriptionError(msg)
    try:
        parts = urlsplit(endpoint)
        host = (parts.hostname or "").lower()
        allowed = host in HOSTS or host.endswith(HOST_SUFFIXES)
        # ユーザ名や別のポートを含む形は、宛先を取り違えうるので受け付けない
        plain = parts.netloc.lower() in (host, f"{host}:443")
    except ValueError:
        allowed = plain = False
        parts = None
    if not (allowed and plain and parts.scheme == "https"):
        msg = "endpoint is not a supported push service."
        raise SubscriptionError(msg)
    return endpoint


def _key_of(endpoint: str) -> str:
    return f"{PREFIX}:{hashlib.sha256(endpoint.encode()).hexdigest()[:32]}"


def subscribe(client: Redis, form: object) -> None:
    """端末を登録する。同じ宛先なら上書きする。"""
    if not isinstance(form, dict) or not isinstance(form.get("keys"), dict):
        msg = "endpoint and keys are required."
        raise SubscriptionError(msg)
    endpoint = check_endpoint(form.get("endpoint"))
    keys = form["keys"]
    try:
        receiver, auth = decode(keys.get("p256dh")), decode(keys.get("auth"))
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), receiver)
        if len(receiver) != 65 or len(auth) != 16:
            raise ValueError
    except (TypeError, ValueError):
        msg = "invalid keys."
        raise SubscriptionError(msg) from None
    client.hset(_key_of(endpoint), mapping={
        "endpoint": endpoint, "p256dh": encode(receiver), "auth": encode(auth),
        "lang": "ja" if form.get("lang") == "ja" else "en",
        **{kind: "0" if form.get(kind) is False else "1" for kind in CHOICES}})


def unsubscribe(client: Redis, endpoint: object) -> None:
    if not isinstance(endpoint, str):
        msg = "endpoint is required."
        raise SubscriptionError(msg)
    client.delete(_key_of(endpoint))


# ---- 送信 ----------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: object) -> None:
        return None   # 配信先の応答で、ほかの宛先へ通信しない


_opener = urllib.request.build_opener(_NoRedirect)


def post(endpoint: str, body: bytes, headers: dict[str, str]) -> int:
    """応答の状態コードを返す。通信できなければ OSError。"""
    request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")  # noqa: S310
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            return response.status
    except urllib.error.HTTPError as e:
        e.close()
        return e.code


def send(subscription: dict[str, str], event: dict, key: ec.EllipticCurvePrivateKey) -> int:
    lang = subscription.get("lang") if subscription.get("lang") in MESSAGES else "en"
    messages = MESSAGES[lang]
    text = (event.get("texts") or {}).get(lang) or event["text"]
    # ログインの通知は、そのサイトの設定を開く。ほかは状況を開く
    url = f"/?profile={event['profile']}" if event.get("profile") else "/?tab=jobs"
    payload = json.dumps({"title": messages[event["kind"]], "body": text[:MAX_TEXT], "url": url},
                         ensure_ascii=False).encode()
    body = encrypt(payload, decode(subscription["p256dh"]), decode(subscription["auth"]))
    return post(subscription["endpoint"], body, {
        "Authorization": authorization(subscription["endpoint"], key),
        "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
        "TTL": str(push_events.MAX_AGE)})


def _deliver(client: Redis, event: dict) -> None:
    """1 件を登録した端末へ送る。一時的に送れなかった端末があれば、間を空けて積み直す。"""
    keys = event.get("to")
    if keys is None:
        keys = list(client.scan_iter(match=f"{PREFIX}:*", count=200))
    choice = "failed" if event["kind"] == "login" else event["kind"]
    subscriptions = [(k, s) for k in keys if (s := client.hgetall(k)) and s.get(choice) != "0"]
    if not subscriptions:
        return   # 受け取る端末が無ければ、すぐに捨てる
    vapid = private_key()
    again = []
    for name, subscription in subscriptions:
        try:
            status = send(subscription, event, vapid)
        except OSError as e:
            print("WARNING: cannot reach the push service:", e)
            again.append(name)
            continue
        except Exception as e:  # noqa: BLE001 (読めない登録があっても、ほかの端末へは送る)
            print("WARNING: failed to send a notification:", e)
            continue
        if status in (404, 410):   # 端末の登録が無効になった
            client.delete(name)
        elif status == 429 or status >= 500:
            again.append(name)
        elif status >= 300:
            print("WARNING: the push service refused a notification:", status)
    if again:
        tries = event.get("tries", 0) + 1
        delay = min(30 * 2 ** tries, MAX_DELAY)
        client.rpush(push_events.KEY, json.dumps(
            {**event, "to": again, "tries": tries, "after": time.time() + delay}, ensure_ascii=False))
        client.expire(push_events.KEY, push_events.MAX_AGE)


def deliver_pending(client: Redis) -> None:
    """列にある出来事を 1 回ずつ扱う。"""
    for _ in range(client.llen(push_events.KEY)):
        raw = client.lpop(push_events.KEY)
        if raw is None:
            return
        try:
            event = json.loads(raw)
            if time.time() - event["at"] > push_events.MAX_AGE:
                continue
            if event.get("after", 0) > time.time():
                client.rpush(push_events.KEY, raw)
                continue
            _deliver(client, event)
        except (ValueError, KeyError, TypeError) as e:
            print("WARNING: dropped an unreadable notification:", e)


def send_forever(client: Redis) -> None:
    while True:
        try:
            relogin.check_periodically(client)
            deliver_pending(client)
        except Exception as e:  # noqa: BLE001 (保存先が戻ったら続ける)
            print("WARNING: notification sender:", e)
        time.sleep(INTERVAL)
