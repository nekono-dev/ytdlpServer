"""サイトごとの処理 (モジュール) の単体テスト。"""
from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path

from helpers import load_service

ROOT = Path(__file__).resolve().parent.parent
UA = ["--add-headers", "User-Agent:yt-dlp"]
STEP = {"hosts": ["a.example"], "path": "/{x}/v/{rest+}", "set_path": "/v/{rest}"}


def pack(value: object) -> str:
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    return base64.b64encode(raw).decode()


class SiteModulesTest(unittest.TestCase):
    def setUp(self) -> None:
        load_service("api", tempfile.mkdtemp())
        self.m = __import__("site_modules")

    def module(self, *steps: dict) -> dict:
        return self.m.check({"version": 1, "steps": list(steps)})

    def test_standard_rewrites_bilibili_videos(self) -> None:
        video = "https://www.bilibili.com/video/BV1/?p=2&spm=a"
        for url, expected in (
                *((f"https://www.bilibili.com/{lang}/video/BV1/?p=2&spm=a", video)
                  for lang in ("zh-Hans", "zh-Hant", "en", "ja")),
                (video, video),
                ("https://www.bilibili.com/ja/video/BV1", "https://www.bilibili.com/video/BV1"),
                ("http://bilibili.com/en/video/BV1#t", "http://bilibili.com/video/BV1#t"),
                ("bilibili.com/zh-Hans/video/BV1/", "bilibili.com/video/BV1/"),
                ("HTTPS://WWW.Bilibili.com/ja/video/BV1", "HTTPS://WWW.Bilibili.com/video/BV1"),
                ("https://b23.tv/abc", "https://b23.tv/abc")):
            with self.subTest(url=url):
                self.assertEqual(self.m.apply(url), (expected, UA))

    def test_standard_leaves_other_urls(self) -> None:
        for url in ("https://space.bilibili.com/1/video", "https://www.bilibili.com/bangumi/play/ep1",
                    "https://bilibili.com.example.com/ja/video/BV1", "https://example.com/www.bilibili.com/ja/video/BV1",
                    "https://www.bilibili.com/ja/video/", "https://www.bilibili.com/", "https://www.bilibili.tv/en/video/1",
                    "ytsearch:https://www.bilibili.com/ja/video/BV1", "u", ""):
            with self.subTest(url=url):
                self.assertEqual(self.m.apply(url), (url, []))

    def test_steps_run_in_order_on_the_rewritten_url(self) -> None:
        after = {"hosts": ["a.example"], "path": "/v/{rest+}", "options": ["-f", "b"]}
        both = {**after, "set_path": "/w/{rest}", "options": ["--no-mtime"]}
        url = "https://a.example:8443/ja/v/1/2?q=/x/v/3"
        self.assertEqual(self.m.apply(url, self.module(STEP, after, both)),
                         ("https://a.example:8443/w/1/2?q=/x/v/3", ["-f", "b", "--no-mtime"]))
        self.assertEqual(self.m.apply(url, self.module(after, STEP)), ("https://a.example:8443/v/1/2?q=/x/v/3", []))

    def test_given_module_replaces_standard(self) -> None:
        url = "https://www.bilibili.com/ja/video/BV1"
        self.assertEqual(self.m.apply(url, self.module()), (url, []))

    def test_decode(self) -> None:
        self.assertEqual((self.m.decode(None), self.m.decode("")), (None, None))
        module = {"version": 1, "steps": [{**STEP, "options": ["--add-headers", "X-A:日本 語"]}]}
        self.assertEqual(self.m.decode(pack(json.dumps(module, ensure_ascii=False).encode())), module)

    def test_invalid_modules_are_rejected(self) -> None:
        def one(**kw: object) -> dict:
            return {"version": 1, "steps": [{k: v for k, v in {**STEP, **kw}.items() if v is not None}]}

        big = pack(b" " * self.m.MAX_BYTES + b"{}")
        for raw, reason in (
                (1, "base64 string"), ("***", "base64"), ("日本", "base64"), (big, "at most"), (big * 9, "at most"),
                (pack(b"\xff"), "JSON"), (pack(b"{\n\n!"), "JSON (line 3)"), (pack(b"[" * 16000), "JSON"),
                (pack([]), "object"), (pack({}), "version"), (pack({"version": 2, "steps": []}), "version"),
                (pack({"version": True, "steps": []}), "version"), (pack({"version": 1}), "steps"),
                (pack({"version": 1, "steps": [], "x": 1}), "'x'"), (pack({"version": 1, "steps": [1]}), "step 1"),
                (pack(one(exec="id")), "'exec'"), (pack(one(hosts=[])), "hosts"), (pack(one(hosts="a.example")), "hosts"),
                (pack(one(hosts=["https://a.example"])), "hosts"), (pack(one(path="v")), "path"), (pack(one(path=None)), "path"),
                (pack(one(path="/{rest+}/v")), "end"), (pack(one(path="/a{x}")), "alone"), (pack(one(path="/{x}/{x}")), "twice"),
                (pack(one(set_path=None)), "needs one of"), (pack(one(set_path="/{y}")), "not in path"),
                (pack(one(set_path="/a?b")), "set_path"), (pack(one(set_path="/a b")), "set_path"),
                (pack(one(set_path="evil")), "set_path"), (pack(one(options="-f b")), "options"),
                (pack(one(options=["--exec", "id"])), "--exec is not allowed"),
                (pack(one(options=["--add-headers", "A:\u0000"])), "control")):
            with self.subTest(reason=reason, raw=str(raw)[:80]), self.assertRaises(self.m.InvalidModuleError) as cm:
                self.m.decode(raw)
            self.assertIn(reason, str(cm.exception))

    def test_standard_file_is_shipped_with_windows_app(self) -> None:
        spec = (ROOT / "services/windows/ytdlp_server.spec").read_text(encoding="utf-8")
        self.assertIn('"common/site_modules.json"', spec)


if __name__ == "__main__":
    unittest.main()
