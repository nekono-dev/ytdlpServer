"""SSL の証明書。PC ごとの発行元と、そこから作るサーバの証明書の 2 段にする。

発行元は iPhone に入れるもので、10 年使う。名前の制限を付けて、LAN 用の IPv4 とこの PC の名前にしか使えないようにする。
サーバの証明書はアプリが作り直すので、iPhone に入れ直さなくてよい。鍵はデータの置き場から出さず、配るのは発行元の証明書だけ。
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

# 発行元を使える範囲 (gateway.LAN と同じ)
NETWORKS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8")
CA_DAYS = 3650
SERVER_DAYS = 397   # これより長いと、iPhone が受け付けない
RENEW_DAYS = 30
LABEL = re.compile(r"[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?", re.IGNORECASE)


@dataclass(frozen=True)
class Files:
    ca: Path       # 配る証明書
    cert: Path     # サーバの証明書
    key: Path      # サーバの鍵


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _names(computer: str) -> list[str]:
    """発行元を使える名前。localhost を必ず入れて、名前の制限が空にならないようにする。"""
    computer = computer.lower()
    return ["localhost", computer, f"{computer}.local"] if LABEL.fullmatch(computer) else ["localhost"]


def _write_key(path: Path, key: ec.EllipticCurvePrivateKey) -> None:
    path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def _pem(cert: x509.Certificate) -> bytes:
    return cert.public_bytes(serialization.Encoding.PEM)


def _builder(subject: str, issuer: x509.Name, public: ec.EllipticCurvePublicKey, days: int) -> x509.CertificateBuilder:
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject[:64])])
    return (x509.CertificateBuilder().subject_name(name).issuer_name(issuer).public_key(public)
            .serial_number(x509.random_serial_number())
            .not_valid_before(_now() - dt.timedelta(days=1))   # iPhone の時計が少し遅れていても使える
            .not_valid_after(_now() + dt.timedelta(days=days))
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public), critical=False))


def _usage(*, ca: bool) -> x509.KeyUsage:
    return x509.KeyUsage(digital_signature=not ca, content_commitment=False, key_encipherment=False,
                         data_encipherment=False, key_agreement=False, key_cert_sign=ca, crl_sign=ca,
                         encipher_only=False, decipher_only=False)


def _make_ca(folder: Path, computer: str) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = f"ytdlp Server ({computer})"
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject[:64])])
    permitted = [x509.IPAddress(ipaddress.ip_network(n)) for n in NETWORKS] + [x509.DNSName(n) for n in _names(computer)]
    cert = (_builder(subject, name, key.public_key(), CA_DAYS)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(_usage(ca=True), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.NameConstraints(permitted, None), critical=True)
            .sign(key, hashes.SHA256()))
    _write_key(folder / "ca-key.pem", key)
    (folder / "ca.pem").write_bytes(_pem(cert))


def _load_ca(folder: Path) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey] | None:
    try:
        cert = x509.load_pem_x509_certificate((folder / "ca.pem").read_bytes())
        key = serialization.load_pem_private_key((folder / "ca-key.pem").read_bytes(), None)
    except (OSError, ValueError):
        return None
    return cert, key


def _permitted_names(ca: x509.Certificate) -> list[str]:
    constraints = ca.extensions.get_extension_for_class(x509.NameConstraints).value
    return [n.value for n in constraints.permitted_subtrees if isinstance(n, x509.DNSName)]


def _server_is_current(folder: Path, ca: x509.Certificate, addresses: list[str]) -> bool:
    try:
        cert = x509.load_pem_x509_certificate((folder / "server.pem").read_bytes())
        serialization.load_pem_private_key((folder / "server-key.pem").read_bytes(), None)
        cert.verify_directly_issued_by(ca)
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except Exception:  # noqa: BLE001 (読めないもの、ほかの発行元のものは、作り直す)
        return False
    return (cert.not_valid_after_utc - _now() > dt.timedelta(days=RENEW_DAYS)
            and set(addresses) <= {str(a) for a in san.get_values_for_type(x509.IPAddress)})


def ensure(folder: Path, computer: str, address: str) -> Files:
    """証明書をそろえる。発行元が無ければ作り、サーバの証明書は、期限が近いか宛先が足りなければ作り直す。

    address は、この PC の LAN のアドレス。分からなければ空文字。
    """
    folder.mkdir(parents=True, exist_ok=True)
    ca = _load_ca(folder)
    if ca is None:
        _make_ca(folder, computer)
        ca = _load_ca(folder)
    cert, ca_key = ca
    addresses = ["127.0.0.1", *([address] if address else [])]
    if not _server_is_current(folder, cert, addresses):
        key = ec.generate_private_key(ec.SECP256R1())
        names = _permitted_names(cert)
        server = (_builder("ytdlp Server", cert.subject, key.public_key(), SERVER_DAYS)
                  .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                  .add_extension(_usage(ca=False), critical=True)
                  .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                  .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(cert.public_key()), critical=False)
                  .add_extension(x509.SubjectAlternativeName(
                      [x509.IPAddress(ipaddress.ip_address(a)) for a in addresses] + [x509.DNSName(n) for n in names]),
                      critical=False)
                  .sign(ca_key, hashes.SHA256()))
        _write_key(folder / "server-key.pem", key)
        (folder / "server.pem").write_bytes(_pem(server))
        print("INFO: made a server certificate for:", ", ".join(addresses + names))
    return Files(folder / "ca.pem", folder / "server.pem", folder / "server-key.pem")
