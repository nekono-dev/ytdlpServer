#!/usr/bin/env python3
"""ランディングページのリンクカードのURLを、配置先に合わせて書き換える。

使い方:
  rewrite-landing-card-urls.py <index.html> <本番のベースURL> <配置先のベースURL>

landing/index.html の og:url / og:image / twitter:image は本番の絶対URLで
書いてある。共有先のクローラは相対URLを解決しないことがあるため、絶対URLが
要る。ただしプレビュー (pr-preview/pr-<番号>/) にそのまま配置すると、
og:image がまだ本番に無い絵 (404) を指してカードの絵が出ない。
そこで配置時に、配置先のベースURLへ書き換える。

あわせて、og:image / twitter:image には絵の内容ハッシュを版として付ける
(og.png?v=<ハッシュ>)。共有先は同じURLのカードをキャッシュするため、
URLが同じままだと、絵や文言を直しても旧いカードが出続けることがある。
絵が変わればURLも変わるので、共有先が取り直す。

対象のメタタグが無い、または本番のベースURLで始まっていない場合は、
無言で壊れたカードを配置しないよう、失敗して止める。
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

# 書き換えるメタタグ。og:image:width などはURLではないので対象外
TARGETS = ("og:url", "og:image", "twitter:image")
# 版を付けるメタタグ (絵のURL)
IMAGE_TARGETS = ("og:image", "twitter:image")


def rewrite(html: str, production_base: str, destination_base: str,
            image_version: str) -> str:
    for name in TARGETS:
        pattern = re.compile(
            r'(<meta\s+(?:property|name)="' + re.escape(name) + r'"\s+content=")([^"]*)(")'
        )
        match = pattern.search(html)
        if match is None:
            raise ValueError(f"{name} のメタタグがありません")
        url = match.group(2)
        if not url.startswith(production_base):
            raise ValueError(f"{name} が本番のベースURLで始まっていません: {url}")
        new_url = destination_base + url[len(production_base):]
        if name in IMAGE_TARGETS:
            new_url += f"?v={image_version}"
        html = pattern.sub(
            lambda m, u=new_url: m.group(1) + u + m.group(3),
            html,
            count=1,
        )
    return html


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        return 1
    path = Path(argv[1])
    production_base, destination_base = argv[2], argv[3]
    for base in (production_base, destination_base):
        if not base.endswith("/"):
            print(f"ERROR: ベースURLは / で終えてください: {base}", file=sys.stderr)
            return 1
    image = path.parent / "og.png"
    if not image.is_file():
        print(f"ERROR: カードの絵がありません: {image}", file=sys.stderr)
        return 1
    image_version = hashlib.sha256(image.read_bytes()).hexdigest()[:12]
    try:
        rewritten = rewrite(path.read_text(encoding="utf-8"), production_base,
                            destination_base, image_version)
    except ValueError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    path.write_text(rewritten, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
