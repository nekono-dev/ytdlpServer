"""操作画面の文に、英語の対訳がそろっていることの検査。"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services/common"))
import ytdlp_options  # noqa: E402

SRC = ROOT / "services/web/src"
JA = re.compile(r"[ぁ-んァ-ヶ一-龠]")


def dictionary() -> dict[str, str]:
    text = (SRC / "en.js").read_text(encoding="utf-8")
    pairs = json.loads(text.removeprefix("export default ").rstrip().removesuffix(";"), object_pairs_hook=list)
    assert len(pairs) == len(dict(pairs)), "同じ文が 2 度ある"
    return dict(pairs)


def code(name: str) -> str:
    """コメントを除いた中身。"""
    text = (SRC / name).read_text(encoding="utf-8")
    text = re.sub(r"<!--.*?-->|/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(^|\s)//\s.*$", "", text, flags=re.M)


class I18nTest(unittest.TestCase):
    def setUp(self) -> None:
        self.en = dictionary()

    def test_screen_texts_are_translated(self) -> None:
        """画面のコードにある日本語は、すべて引用符で囲んだ 1 つの文で、対訳がある。"""
        for name in ("app.js", "login.js", "api.js", "notify.js"):
            for piece in re.split(r'["\n]', code(name)):
                # 引用符の外に書いた文や、つなぎ合わせた文は、対訳表に無いためここで見つかる
                if JA.search(piece) and piece != "日本語":  # 言語の名前は、その言語のまま出す
                    with self.subTest(file=name, text=piece):
                        self.assertTrue(piece in self.en, "en.js に無い")
        for sentence in re.findall(r'data-(?:label|text)="([^"]*)"', code("index.html")):
            with self.subTest(file="index.html", text=sentence):
                self.assertTrue(sentence in self.en, "en.js に無い")

    def test_server_messages_are_translated(self) -> None:
        """画面にそのまま出る、サーバの日本語の理由にも対訳がある。"""
        source = "".join((ROOT / p).read_text(encoding="utf-8") for p in (
            "services/browser/src/session.py", "services/api/src/intakes.py", "services/worker/src/download.py",
            "services/common/ytdlp_process.py", "services/common/file_names.py",
            "services/windows/src/windows_browser.py"))
        source = re.sub(r'"\n\s*"', "", source)  # 行をまたぐ文をつなぐ
        found = [m for m in re.findall(r'SessionError\(\s*\d+,\s*"([^"]+)"', source) if JA.search(m)]
        found += re.findall(r'user_message = "([^"]+)"', source)
        found += [m for m in re.findall(r'"ERROR: ([^"]+)"', source) if JA.search(m)]
        self.assertGreaterEqual(len(found), 10)
        for sentence in found:
            with self.subTest(text=sentence):
                self.assertTrue(sentence in self.en, "en.js に無い")

    def test_auto_options_match_server(self) -> None:
        """空の欄に示す「自動で付くオプション」を、サーバが実際に付けている。"""
        shown = re.search(r"const AUTO = (\[.*?\]);", code("app.js"), re.S)
        added = " ".join((ROOT / p).read_text(encoding="utf-8") for p in (
            "services/api/src/probe.py", "services/common/ytdlp_options.py", "services/api/yt-dlp.conf"))
        for option in json.loads(shown[1]):
            for word in option.removesuffix("…").replace("youtube:", "").split():
                with self.subTest(option=option):
                    self.assertIn(word, added)

    def test_help_shows_only_allowed_options(self) -> None:
        """説明の表に載せたオプションは、どれもサーバに断られない。"""
        shown = re.findall(r'^\s+\["(-[^"]+)", "', code("app.js"), re.M)
        self.assertGreater(len(shown), 30)
        for option in shown:
            with self.subTest(option=option):
                ytdlp_options.check_options(option.split())

    def test_placeholders_match(self) -> None:
        for ja, en in self.en.items():
            with self.subTest(text=ja):
                self.assertEqual(sorted(re.findall(r"\{\d\}", ja)), sorted(re.findall(r"\{\d\}", en)))
                self.assertIsNone(JA.search(en))


if __name__ == "__main__":
    unittest.main()
