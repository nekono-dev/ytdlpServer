"""Windows 版の SSL の証明書と、ネットワークの値 (services/windows/src/certs.py・netinfo.py)。"""
import datetime as dt
import ipaddress
import os
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT

SRC = str(ROOT / "services/windows/src")
try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
except ImportError:
    x509 = None


def load(name: str) -> object:
    sys.modules.pop(name, None)
    sys.path.insert(0, SRC)
    try:
        return __import__(name)
    finally:
        sys.path.remove(SRC)


def handshake(ca: Path, cert: Path, key: Path, host: str) -> None:
    """ca だけを信頼する端末が host につないだときの、証明書の検証 (OpenSSL)。失敗すると SSLError。"""
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    client = ssl.create_default_context(cafile=str(ca))
    if not client.get_ca_certs():
        raise AssertionError("発行元を読み込めない")
    to_server, to_client = ssl.MemoryBIO(), ssl.MemoryBIO()
    ends = [client.wrap_bio(to_client, to_server, server_hostname=host),
            server.wrap_bio(to_server, to_client, server_side=True)]
    for _ in range(10):
        waiting = 0
        for end in ends:
            try:
                end.do_handshake()
            except ssl.SSLWantReadError:
                waiting += 1
        if not waiting:
            return
    raise AssertionError("つながらない")


@unittest.skipIf(x509 is None, "cryptography is not installed")
class CertsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.certs = load("certs")
        self.folder = Path(tempfile.mkdtemp(prefix="証明書 ")) / "certs"

    def read(self, path: Path) -> object:
        return x509.load_pem_x509_certificate(path.read_bytes())

    def test_trusted_for_lan_address_and_computer_name(self) -> None:
        files = self.certs.ensure(self.folder, "DESKTOP-01", "192.168.1.23")
        for host in ("192.168.1.23", "127.0.0.1", "desktop-01", "desktop-01.local", "localhost"):
            with self.subTest(host=host):
                handshake(files.ca, files.cert, files.key, host)
        self.assertEqual(self.read(files.ca).subject.rfc4514_string(), "CN=ytdlp Server (DESKTOP-01)")
        days = (self.read(files.cert).not_valid_after_utc - dt.datetime.now(dt.timezone.utc)).days
        self.assertTrue(395 <= days <= 397, days)

    def issue(self, name: object) -> tuple[Path, Path, Path]:
        """発行元の鍵が盗まれたとして、name の証明書を作る。"""
        files = self.certs.ensure(self.folder, "DESKTOP-01", "192.168.1.23")
        ca = self.read(files.ca)
        ca_key = serialization.load_pem_private_key((self.folder / "ca-key.pem").read_bytes(), None)
        key = ec.generate_private_key(ec.SECP256R1())
        cert = (self.certs._builder("x", ca.subject, key.public_key(), 30)
                .add_extension(x509.SubjectAlternativeName([name]), critical=False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), critical=False)
                .sign(ca_key, hashes.SHA256()))
        self.certs._write_key(self.folder / "other-key.pem", key)
        (self.folder / "other.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        return files.ca, self.folder / "other.pem", self.folder / "other-key.pem"

    def test_cannot_be_used_for_other_sites(self) -> None:
        for name, host in ((x509.DNSName("example.com"), "example.com"),
                           (x509.IPAddress(ipaddress.ip_address("203.0.113.5")), "203.0.113.5"),
                           (x509.IPAddress(ipaddress.ip_address("2001:db8::1")), "2001:db8::1")):
            with self.subTest(host=host):
                with self.assertRaisesRegex(ssl.SSLCertVerificationError, "permitted subtree"):
                    handshake(*self.issue(name), host)

    def test_new_server_certificate_keeps_the_issuer(self) -> None:
        files = self.certs.ensure(self.folder, "DESKTOP-01", "192.168.1.23")
        ca, first = files.ca.read_bytes(), files.cert.read_bytes()
        self.certs.ensure(self.folder, "DESKTOP-01", "192.168.1.23")
        self.assertEqual(files.cert.read_bytes(), first, "変わらなければ作り直さない")
        self.certs.ensure(self.folder, "DESKTOP-01", "10.0.0.5")   # アドレスが変わった
        second = files.cert.read_bytes()
        self.assertNotEqual(second, first)
        handshake(files.ca, files.cert, files.key, "10.0.0.5")
        later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=397 - 29)   # 期限が近い
        with mock.patch.object(self.certs, "_now", return_value=later):
            self.certs.ensure(self.folder, "DESKTOP-01", "10.0.0.5")
        self.assertNotEqual(files.cert.read_bytes(), second)
        self.assertEqual(files.ca.read_bytes(), ca)

    def test_distributed_file_has_no_key(self) -> None:
        files = self.certs.ensure(self.folder, "PC", "")
        text = files.ca.read_text()
        self.assertIn("BEGIN CERTIFICATE", text)
        self.assertNotIn("PRIVATE KEY", text)

    def test_computer_name_that_is_not_a_host_name(self) -> None:
        files = self.certs.ensure(self.folder, "わたしの PC", "192.168.1.23")
        handshake(files.ca, files.cert, files.key, "192.168.1.23")
        with self.assertRaises(ssl.SSLCertVerificationError):
            handshake(*self.issue(x509.DNSName("example.com")), "example.com")


class NetworkTest(unittest.TestCase):
    def setUp(self) -> None:
        sys.modules.pop("gateway", None)
        try:
            self.n = load("netinfo")
        except ImportError:
            self.skipTest("aiohttp is not installed")

    def read(self, found: object, address: str = "192.168.1.23") -> dict:
        with mock.patch.object(self.n, "lan_address", return_value=address), \
                mock.patch.object(self.n, "_query", side_effect=[found]):
            return self.n.network()

    def test_values(self) -> None:
        self.assertEqual(self.read({"prefix": 24, "gateway": "192.168.1.1", "dns": "192.168.1.2", "dhcp": "Enabled"}), {
            "address": "192.168.1.23", "mask": "255.255.255.0", "prefix": 24,
            "gateway": "192.168.1.1", "dns": "192.168.1.2", "dhcp": True})
        self.assertFalse(self.read({"dhcp": "Disabled"})["dhcp"])

    def test_unknown_values_are_none(self) -> None:
        values = self.read({"gateway": "0.0.0.0", "dns": None, "dhcp": "?"})
        self.assertEqual({k for k, v in values.items() if v is None}, {"mask", "prefix", "gateway", "dns", "dhcp"})
        self.assertEqual(self.read(OSError("no powershell"))["address"], "192.168.1.23")
        self.assertIsNone(self.read({}, address="")["address"])

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_real_values_on_windows(self) -> None:
        values = self.n.network()
        self.assertEqual({k for k, v in values.items() if v is None}, set(), values)
