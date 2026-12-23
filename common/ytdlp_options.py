"""yt-dlp へ渡すオプションの共通処理 (API の解析と worker の実行で同じ規則を使う)。"""
from __future__ import annotations

import re

# 子供向け動画などは既定クライアントだけでは取得できず "この動画はご覧いただけません" となる。
# PO Token が必要な mweb クライアントを既定に追加して取得できるようにする。
YOUTUBE_PLAYER_CLIENT = "player_client=default,mweb"
YOUTUBE_ARGS_PATTERN = re.compile(r"^youtube:", re.IGNORECASE)


def with_youtube_defaults(options: list[str]) -> list[str]:
    """`--extractor-args youtube:...` に player_client の既定値を補って返す。

    yt-dlp は同じ抽出器への --extractor-args を後勝ちで上書きするため、
    設定ファイルではなく、ユーザ指定の youtube: 引数へ直接マージする。
    ユーザが player_client を明示している場合はそれを尊重する。
    """
    result = list(options)
    found = False
    for i, opt in enumerate(result):
        if opt == "--extractor-args" and i + 1 < len(result):
            index, prefix, value = i + 1, "", result[i + 1]
        elif opt.startswith("--extractor-args="):
            index, prefix, value = i, "--extractor-args=", opt.split("=", 1)[1]
        else:
            continue

        if not YOUTUBE_ARGS_PATTERN.match(value):
            continue

        found = True
        if "player_client=" not in value:
            result[index] = f"{prefix}{value.rstrip(';')};{YOUTUBE_PLAYER_CLIENT}"

    if not found:
        result += ["--extractor-args", f"youtube:{YOUTUBE_PLAYER_CLIENT}"]

    return result
