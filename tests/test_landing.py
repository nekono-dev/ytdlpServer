"""公開するランディングページの組み立て (.github/scripts/build-landing.py) と、お試しページの模擬の検査。"""
from __future__ import annotations

import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_landing", ROOT / ".github/scripts/build-landing.py")
build_landing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_landing)


class BuildLandingTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "landing"

    def test_build(self) -> None:
        """ランディングページと操作画面がそろい、読み込むファイルがすべてあること。2 回目は作り直すこと。"""
        build_landing.build(self.out)
        (self.out / "old.txt").write_text("x", encoding="utf-8")
        build_landing.build(self.out)
        self.assertFalse((self.out / "old.txt").exists())
        for name in ("index.html", "og.png"):
            self.assertEqual((self.out / name).read_bytes(), (ROOT / "landing" / name).read_bytes())
        demo = self.out / "demo"
        for name in ("app.js", "login.js", "api.js", "style.css"):
            self.assertEqual((demo / name).read_bytes(), (ROOT / "services/web/src" / name).read_bytes())
        page = (demo / "index.html").read_text(encoding="utf-8")
        links = re.findall(r'(?:src|href)="([^"]+)"', page)
        self.assertIn("guide.js", links)
        for link in links:
            self.assertTrue((demo / link).is_file(), link)

    def test_no_install_or_push(self) -> None:
        """端末への登録に使うものを含まず、検索に載せないこと。"""
        build_landing.build(self.out)
        names = {p.name for p in (self.out / "demo").iterdir()}
        self.assertFalse(names & {"sw.js", "manifest.json", "setup.html", "setup.js"})
        page = (self.out / "demo/index.html").read_text(encoding="utf-8")
        self.assertNotIn("manifest", page)
        self.assertNotIn("apple-mobile-web-app-capable", page)
        self.assertIn('content="noindex"', page)

    def test_missing_mark(self) -> None:
        """操作画面が変わり、差し込む目印が無くなったら失敗すること。"""
        page = (ROOT / "services/web/src/index.html").read_text(encoding="utf-8")
        with self.assertRaises(ValueError):
            build_landing.demo_page(page.replace("<body>", '<body class="x">'))

    def test_keep_other_folder(self) -> None:
        """組み立てたものではないフォルダを消さないこと。"""
        self.out.mkdir()
        (self.out / "mine.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(ValueError):
            build_landing.build(self.out)
        self.assertTrue((self.out / "mine.txt").exists())

    def test_initial(self) -> None:
        """模擬が返す規定値が、本物の API と同じであること。"""
        source = (ROOT / "services/api/src/site_settings.py").read_text(encoding="utf-8")
        line = re.search(r"^INITIAL = .+$", source, re.M)[0]
        self.assertIn(f"const {line};\n", (ROOT / "landing/demo/server.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
