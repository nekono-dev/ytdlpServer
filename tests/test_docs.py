"""文書の中のリンクが切れていないことの検査。"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def body(path: Path) -> str:
    """コードの例を除いた本文。"""
    return re.sub(r"^```.*?^```", "", path.read_text(encoding="utf-8"), flags=re.M | re.S)


def anchors(path: Path) -> set[str]:
    """見出しから、GitHub が付けるリンク先の名前を作る。"""
    heads = re.findall(r"^#+ (.+)$", body(path), re.M)
    return {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in heads}


class DocsTest(unittest.TestCase):
    def test_links(self) -> None:
        """相対リンクと、リポジトリを指すランディングページのリンクの先があること。"""
        for path in [*ROOT.glob("README*.md"), *ROOT.glob("docs/**/*.md")]:
            for link in re.findall(r"\]\((?!https?:)([^)\s]+)\)", body(path)):
                name, _, anchor = link.partition("#")
                target = (path.parent / name).resolve() if name else path
                with self.subTest(file=str(path.relative_to(ROOT)), link=link):
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, anchors(target))
        page = (ROOT / "landing/index.html").read_text(encoding="utf-8")
        links = re.findall(r'href="https://github\.com/nekono-dev/ytdlpServer/blob/main/([^"#]+)', page)
        self.assertTrue(links)
        for link in links:
            with self.subTest(file="landing/index.html", link=link):
                self.assertTrue((ROOT / link).exists())

    def test_env_template_matches_compose(self) -> None:
        """設定の見本に、compose が読む変数がすべて載っていて、余分なものが無いこと。

        COMPOSE_PROFILES は、compose 自身が読む。
        """
        compose = "".join(p.read_text(encoding="utf-8") for p in ROOT.glob("docker-compose*.yml"))
        template = (ROOT / ".env.template").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"^#?([A-Z_]+)=", template, re.M)), {"COMPOSE_PROFILES", *re.findall(r"\$\{([A-Z_]+)", compose)})


if __name__ == "__main__":
    unittest.main()
