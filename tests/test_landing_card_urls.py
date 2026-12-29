"""ランディングページのリンクカードのURL書き換えの検査。

プレビュー (pr-preview/pr-<番号>/) へ配置したとき、og:image が本番に
まだ無い絵を指してカードの絵が出なくなる誤りを防ぐ。
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / ".github/scripts/rewrite-landing-card-urls.py"
PRODUCTION = "https://nekono-dev.github.io/ytdlpServer/"
PREVIEW = PRODUCTION + "pr-preview/pr-22/"


class LandingCardUrlsTest(unittest.TestCase):
    def rewrite(self, destination: str, html: str | None = None) -> subprocess.CompletedProcess:
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        page = Path(tmp) / "index.html"
        shutil.copy(ROOT / "landing/og.png", Path(tmp) / "og.png")
        if html is None:
            shutil.copy(ROOT / "landing/index.html", page)
        else:
            page.write_text(html, encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(HELPER), str(page), PRODUCTION, destination],
            capture_output=True, text=True)
        result.page = page.read_text(encoding="utf-8")  # type: ignore[attr-defined]
        return result

    def image_version(self) -> str:
        return hashlib.sha256((ROOT / "landing/og.png").read_bytes()).hexdigest()[:12]

    def test_preview_points_at_preview_image(self) -> None:
        result = self.rewrite(PREVIEW)
        self.assertEqual(result.returncode, 0, result.stderr)
        version = self.image_version()
        self.assertIn(f'<meta property="og:url" content="{PREVIEW}">', result.page)
        self.assertIn(
            f'<meta property="og:image" content="{PREVIEW}og.png?v={version}">', result.page)
        self.assertIn(
            f'<meta name="twitter:image" content="{PREVIEW}og.png?v={version}">', result.page)
        # 本番のURLそのものが残っていないこと
        self.assertNotIn(f'content="{PRODUCTION}"', result.page)
        self.assertNotIn(f'content="{PRODUCTION}og.png"', result.page)

    def test_production_only_adds_image_version(self) -> None:
        result = self.rewrite(PRODUCTION)
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = (ROOT / "landing/index.html").read_text(encoding="utf-8").replace(
            PRODUCTION + "og.png", PRODUCTION + f"og.png?v={self.image_version()}")
        self.assertEqual(result.page, expected)

    def test_missing_meta_fails(self) -> None:
        result = self.rewrite(PREVIEW, "<html><head></head></html>")
        self.assertNotEqual(result.returncode, 0)

    def test_wrong_base_fails(self) -> None:
        html = (ROOT / "landing/index.html").read_text(encoding="utf-8").replace(
            PRODUCTION + "og.png", "og.png")
        result = self.rewrite(PREVIEW, html)
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
