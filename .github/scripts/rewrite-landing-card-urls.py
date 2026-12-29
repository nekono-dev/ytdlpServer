#!/usr/bin/env python3
"""ランディングページのリンクカードのURLを、配置先に合わせて書き換える。

使い方:
  rewrite-landing-card-urls.py <index.html> <本番のベースURL> <配置先のベースURL>

landing/index.html の og:url / og:image / twitter:image は本番の絶対URLで
書いてある。共有先のクローラは相対URLを解決しないことがあるため、絶対URLが
要る。ただしプレビュー (pr-preview/pr-<番号>/) にそのまま配置すると、
og:image がまだ本番に無い絵 (404) を指してカードの絵が出ない。
そこで配置時に、配置先のベースURLへ書き換える。本番への配置では
同じURL同士の書き換えになり、内容は変わらない。

対象のメタタグが無い、または本番のベースURLで始まっていない場合は、
無言で壊れたカードを配置しないよう、失敗して止める。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# 書き換えるメタタグ。og:image:width などはURLではないので対象外
TARGETS = ("og:url", "og:image", "twitter:image")


def rewrite(html: str, production_base: str, destination_base: str) -> str:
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
        html = pattern.sub(
            lambda m: m.group(1) + destination_base + url[len(production_base):] + m.group(3),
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
    try:
        rewritten = rewrite(path.read_text(encoding="utf-8"), production_base, destination_base)
    except ValueError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    path.write_text(rewritten, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
