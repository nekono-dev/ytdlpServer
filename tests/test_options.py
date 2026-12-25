"""options の許可リストの単体テスト。"""
from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from helpers import load_service

ROOT = Path(__file__).resolve().parent.parent


class OptionsTest(unittest.TestCase):
    def setUp(self) -> None:
        load_service("api", tempfile.mkdtemp())
        self.o = __import__("ytdlp_options")

    def assert_ok(self, text: str) -> None:
        self.assertIsNone(self.o.check_options(text.split()), text)

    def assert_ng(self, text: str) -> str:
        with self.assertRaises(self.o.InvalidOptionsError, msg=text) as cm:
            self.o.check_options(text.split())
        return str(cm.exception)

    def test_all_allowed_options(self) -> None:
        self.assertEqual(self.o.ALLOWED_FLAGS & self.o.ALLOWED_WITH_VALUE, set())
        for name in self.o.ALLOWED_FLAGS:
            self.assert_ok(name)
            self.assert_ng(f"{name}=yes")
            self.assert_ng(f"{name} stray")
        for name in self.o.ALLOWED_WITH_VALUE:
            self.assert_ok(f"{name} v")
            self.assertIn("requires a value", self.assert_ng(name))
            (self.assert_ok if name.startswith("--") else self.assert_ng)(f"{name}=v")

    def test_disallowed_options(self) -> None:
        for text in ("--exec id", "--exec=id", "--exec-before-download id",
                     "--use-postprocessor Exec", "--config-locations /x", "--plugin-dirs /x",
                     "--ffmpeg-location /x", "--downloader-args ffmpeg:x", "--alias a b",
                     "-o infojson:/tmp/x", "--output=x", "--print-to-file title /x",
                     "--download-archive /x", "-P /x", "-a /x", "-U", "--brand-new-option"):
            self.assertIn("is not allowed", self.assert_ng(f"-x {text}"), text)

    def test_only_exact_names(self) -> None:
        for text in ("--merge-output mp4", "--exec-b id", "--netrc-cm id", "-4uNAME", "-xk",
                     "-fworst", "-f=worst", "--FORMAT b"):
            self.assert_ng(text)

    def test_values(self) -> None:
        self.assert_ok("--playlist-items -3:")
        self.assert_ok("-f --exec -x")  # yt-dlp も --exec を -f の値として読む
        self.assert_ng("-f --exec id")
        for text in ("http://example.com/other", "--", "-", "-x -- -x", "-x -f"):
            self.assert_ng(text)
        self.assertEqual(self.o.split_options([]), [])
        for bad in ("-x", [1], None):
            with self.assertRaises(self.o.InvalidOptionsError):
                self.o.check_options(bad)

    def test_message_hides_value(self) -> None:
        for text, name in (("--password=TOPSECRET", "--password"), ("-pTOPSECRET", "-p"),
                           ("-u TOPSECRET", "-u"), ("--cookies TOPSECRET", "--cookies"),
                           ("--netrc", "--netrc"), ("--exec=TOPSECRET", "--exec"),
                           ("-fTOPSECRET", "-f"), ("TOPSECRET", "")):
            message = self.assert_ng(text)
            self.assertIn(name, message)
            self.assertNotIn("TOPSECRET", message)
            self.assertEqual("auth_profile" in message, name in self.o.LOGIN_OPTIONS, text)

    def test_manual_matches_allowlist(self) -> None:
        text = (ROOT / "docs/manual/download.md").read_text(encoding="utf-8")
        examples, listed = text.split("### 使えるオプション")
        listed = listed.split("\n## ")[0]
        table = [row.split("|")[2:4] for row in listed.splitlines() if row.startswith("| ")][1:]
        for column, allowed in ((0, self.o.ALLOWED_FLAGS), (1, self.o.ALLOWED_WITH_VALUE)):
            names = {n for row in table for n in re.findall(r"`(-[^`]+)`", row[column])}
            self.assertEqual(names, set(allowed))
        shown = re.findall(r"\| `(-[^`]+)`", examples)
        self.assertGreaterEqual(len(shown), 5)
        for example in shown:
            self.assert_ok(example)


if __name__ == "__main__":
    unittest.main()
