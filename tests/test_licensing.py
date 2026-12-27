"""Windows 版の exe に付けるライセンス文の検査(services/windows/tools/licensing.py)。"""
import importlib.metadata
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services/windows/tools"))
import build  # noqa: E402
import licensing  # noqa: E402

BODY = "Copyright (c) someone. " * 10


class LicensingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp())
        self.r = licensing.Resolver(self.work)
        # exe を作る道具は、このテストの環境には入れない
        self.real = self.r._package
        self.r._package = lambda cid: (
            licensing.Component(cid, cid, "1", "MIT", "https://example.com/", {"LICENSE": BODY})
            if cid == "pyinstaller" else self.real(cid))

    @staticmethod
    def source_of(package: str, name: str) -> str:
        return str(importlib.metadata.distribution(package).locate_file(name))

    def collect(self, inside: list = (), files: list = (), dist: list | None = None) -> dict:
        found = licensing.collect({"inside": list(inside), "files": list(files)},
                                  [n for n, _ in files] if dist is None else dist, self.r)
        return {c.id: c for c in found}

    def test_app_version_comes_from_the_tag(self) -> None:
        for kind, name, want in (("tag", "v1.4", "v1.4"), ("branch", "main", "")):
            with mock.patch.dict(os.environ, {"GITHUB_REF_TYPE": kind, "GITHUB_REF_NAME": name}):
                self.assertEqual(build.app_version(), want)

    def test_parts_built_into_cryptography_are_listed(self) -> None:
        """版を上げて、中に組み込まれる部品が変わったら、ライセンス文を集め直す。"""
        sbom = importlib.metadata.distribution("cryptography").locate_file(
            next(f for f in importlib.metadata.files("cryptography") if f.name == "cryptography-rust.cyclonedx.json"))
        listed = (ROOT / "services/windows/licenses/cryptography-rust.txt").read_text(encoding="utf-8")
        for part in json.loads(Path(sbom).read_text(encoding="utf-8"))["components"]:
            if not part["name"].startswith("cryptography-"):
                self.assertIn(f"- {part['name']} {part['version']}: ", listed)
        self.assertLessEqual({"openssl.txt", "cryptography-rust.txt"}, set(self.collect(
            [["cryptography", self.source_of("cryptography", "cryptography/__init__.py")]])["cryptography"].texts))

    def test_owner_of_each_kind(self) -> None:
        found = self.collect(
            [["aiohttp.web", self.source_of("aiohttp", "aiohttp/web.py")],
             ["json", str(Path(sys.base_prefix) / "lib/json/__init__.py")],
             ["browser", str(ROOT / "services/browser/src/browser.py")]],
            [["libcrypto-3.dll", str(Path(sys.base_prefix) / "DLLs/libcrypto-3.dll")],
             ["version.txt", str(ROOT / "build/windows/version.txt")],
             ["tldextract/.tld_set_snapshot", self.source_of("tldextract", "tldextract/.tld_set_snapshot")],
             ["certifi/cacert.pem", self.source_of("certifi", "certifi/cacert.pem")],
             ["base_library.zip", str(self.work / "login/base_library.zip")]])
        self.assertLessEqual(
            {"aiohttp", "python", "openssl", "tldextract", "certifi", "public-suffix-list",
             "pyinstaller", "microsoft-runtime", licensing.APP}, set(found))
        # 部品の中に含まれるものの本文と、ソースの入手先
        self.assertIn("vendor-llhttp-LICENSE", found["aiohttp"].texts)
        self.assertIn("mpl-2.0.txt", found["certifi"].texts)
        self.assertIn("/certifi/python-certifi/tree/", found["certifi"].source)
        self.assertRegex(found["public-suffix-list"].source, r"/tree/[0-9a-f]{40}$")

    def test_unknown_file_fails(self) -> None:
        with self.assertRaisesRegex(licensing.LicenseError, "mystery.dll"):
            self.collect(files=[["mystery.dll", "/somewhere/else/mystery.dll"]])

    def test_parts_with_incomplete_notices_are_refused(self) -> None:
        for name in ("PIL\\_avif.cp312-win_amd64.pyd", "PIL/_imagingft.cp312-win_amd64.pyd", "ctypes.macholib.dyld"):
            with self.subTest(name=name), self.assertRaisesRegex(licensing.LicenseError, "組み込まないと決めた"):
                self.collect(files=[[name, "-"]])

    def test_parts_inside_python_and_tk(self) -> None:
        base = Path(sys.base_prefix)
        found = self.collect(files=[
            ["python312.dll", str(base / "python312.dll")], ["unicodedata.pyd", str(base / "DLLs/unicodedata.pyd")],
            ["tcl86t.dll", str(base / "DLLs/tcl86t.dll")], ["_tcl_data/init.tcl", str(base / "tcl/tcl8.6/init.tcl")],
            ["_tk_data/tk.tcl", str(base / "tcl/tk8.6/tk.tcl")]])
        self.assertLessEqual({"zlib", "hacl-star", "blake2", "unicode-data", "tcl", "tk"}, set(found))

    def test_jpeg_group_is_credited(self) -> None:
        out = Path(tempfile.mkdtemp())
        licensing.write([licensing.Component("pillow", "pillow", "1", "MIT-CMU", "s", {"LICENSE": BODY})], out)
        self.assertIn("based in part on the work of the Independent JPEG Group",
                      (out / licensing.NOTICES).read_text(encoding="utf-8"))

    def test_file_missing_from_inventory_fails(self) -> None:
        with self.assertRaisesRegex(licensing.LicenseError, "extra.dll"):
            self.collect(dist=["extra.dll"])

    def test_package_without_text_fails(self) -> None:
        original = self.r.component

        def without_text(cid: str, snapshot: str = "") -> licensing.Component:
            c = original(cid, snapshot)
            if cid == "aiohttp":
                c.texts = {}
            return c
        self.r.component = without_text
        with self.assertRaisesRegex(licensing.LicenseError, "aiohttp: ライセンス文がありません"):
            self.collect([["aiohttp.web", self.source_of("aiohttp", "aiohttp/web.py")]])

    def test_copyleft_needs_source(self) -> None:
        mpl = (licensing.TEXTS / "mpl-2.0.txt").read_text(encoding="utf-8")
        c = licensing.Component("x", "x", "1", "MPL-2.0", "", {"LICENSE": mpl})
        self.assertEqual(licensing.problems(c), ["x: ソースの入手先がありません"])

    def test_notice_without_body_fails(self) -> None:
        """requests-file のように、短い告知だけで本文の無いもの。"""
        c = licensing.Component("x", "x", "1", "Apache Software License", "s", {"LICENSE": BODY})
        self.assertEqual(licensing.problems(c), ["x: APACHE のライセンスの本文がありません"])
        self.collect([["requests_file", self.source_of("requests-file", "requests_file/__init__.py")]])

    def test_verify_finds_removed_text(self) -> None:
        components = list(self.collect().values())
        out = Path(tempfile.mkdtemp())
        licensing.write(components, out)
        names = [p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()]

        def read(name: str) -> bytes:
            return (out / name).read_bytes()
        licensing.verify(names, read, components)
        names.remove("licenses/microsoft-runtime/microsoft-runtime.txt")
        with self.assertRaisesRegex(licensing.LicenseError, "microsoft-runtime.txt"):
            licensing.verify(names, read, components)

    def test_bundled_texts_exist(self) -> None:
        for c in self.r.table["components"]:
            self.assertEqual(licensing.problems(self.r.component(c["id"])), [], c["id"])

    def test_no_ytdlp_in_requirements(self) -> None:
        text = (ROOT / "services/windows/requirements.txt").read_text(encoding="utf-8")
        names = [line for line in text.splitlines() if line and not line.startswith("#")]
        self.assertTrue(all("==" in n for n in names))
        self.assertFalse([n for n in names if "yt" in n and "dlp" in n])


if __name__ == "__main__":
    unittest.main()
