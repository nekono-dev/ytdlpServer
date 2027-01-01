#!/usr/bin/env python3
"""公開するランディングページを組み立てる。landing/ の写しに、お試しページ (demo/) が使う操作画面を加える。

使い方: build-landing.py <出力先のフォルダ>

操作画面は services/web/src をそのまま使い、通信の相手だけを landing/demo/ の模擬に替える。
出力先は、前に組み立てたものがあれば作り直す。
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "services/web/src"
# お試しページでは使わないもの。通知の受け取り、ホーム画面への追加、通知の設定の手順
SKIP = ("sw.js", "manifest.json", "setup.*", "windows-*.png")
DATA = ("presets.json", "site_modules.json")

HEAD = """<meta name="robots" content="noindex">
<link rel="stylesheet" href="demo.css">
</head>"""
# 模擬は操作画面より先に、帯は画面の部品がそろってから読み込む
SCRIPTS = """<script src="site.js"></script>
<script src="server.js"></script>
<script type="module" src="app.js"></script>
<script type="module" src="guide.js"></script>"""
EDITS = (
    ('<link rel="manifest" href="manifest.json" crossorigin="use-credentials">\n', ""),
    ('<meta name="apple-mobile-web-app-capable" content="yes">\n', ""),
    ("</head>", HEAD),
    ("<body>", '<body>\n<aside id="demo"></aside>'),
    ('<script type="module" src="app.js"></script>', SCRIPTS),
)


def demo_page(page: str) -> str:
    """操作画面の index.html を、お試しページのものにする。"""
    for old, new in EDITS:
        if page.count(old) != 1:
            raise ValueError(f"services/web/src/index.html に、差し替える目印が 1 つだけある必要があります: {old.strip()}")
        page = page.replace(old, new)
    return page


def build(out: Path) -> None:
    page = demo_page((WEB / "index.html").read_text(encoding="utf-8"))
    if out.exists():
        if any(out.iterdir()) and not (out / "demo/server.js").is_file():
            raise ValueError(f"出力先に、組み立てたものではないファイルがあります: {out}")
        shutil.rmtree(out)
    shutil.copytree(ROOT / "landing", out)
    demo = out / "demo"
    shutil.copytree(WEB, demo, ignore=shutil.ignore_patterns(*SKIP, "index.html"), dirs_exist_ok=True)
    for name in DATA:
        shutil.copy(ROOT / "services/common" / name, demo / name)
    (demo / "index.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("使い方: build-landing.py <出力先のフォルダ>")
    try:
        build(Path(sys.argv[1]).resolve())
    except ValueError as e:
        sys.exit(f"ERROR: {e}")
