"""yt-dlp へ渡すオプションの共通処理 (API の解析と worker の実行で同じ規則を使う)。"""
from __future__ import annotations

import re

# 子供向け動画などは既定クライアントだけでは取得できず "この動画はご覧いただけません" となる。
# PO Token が必要な mweb クライアントを既定に追加して取得できるようにする。
YOUTUBE_PLAYER_CLIENT = "player_client=default,mweb"
YOUTUBE_ARGS_PATTERN = re.compile(r"^youtube:", re.IGNORECASE)

# 利用者が options で指定できるオプション。ここに無いものは拒否する。
# 載せる条件: プログラムを起動・読み込みしない、パスを指定できない、
# サーバの認証情報やファイルを読まない、のすべてを満たすこと。
# 値を取るかどうかを取り違えると、値のつもりの語がオプションとして働くため、
# 足すときは yt-dlp --help で確かめる。
ALLOWED_FLAGS = frozenset({
    # 形式の選択・変換
    "--prefer-free-formats", "--audio-multistreams", "--video-multistreams",
    "-x", "--extract-audio",
    # 字幕・画像・付加情報
    "--write-subs", "--write-auto-subs", "--write-thumbnail",
    "--write-description", "--write-info-json",
    "--embed-subs", "--embed-thumbnail", "--embed-metadata", "--embed-chapters",
    # 対象の選択
    "--no-playlist", "--yes-playlist", "--live-from-start",
    # ファイルの扱い
    "--force-overwrites", "-w", "--no-overwrites", "--no-part", "--no-mtime",
    "--windows-filenames", "--restrict-filenames",
    # 通信
    "-4", "--force-ipv4", "-6", "--force-ipv6",
})
ALLOWED_WITH_VALUE = frozenset({
    # 形式の選択・変換
    "-f", "--format", "-S", "--format-sort", "-t", "--preset-alias",
    "--merge-output-format", "--remux-video", "--recode-video",
    "--audio-format", "--audio-quality",
    # 字幕・画像
    "--sub-langs", "--sub-format", "--convert-subs", "--convert-thumbnails",
    # 対象の選択
    "-I", "--playlist-items", "--match-filters", "--download-sections",
    "--sponsorblock-mark", "--sponsorblock-remove",
    # ファイルの扱い
    "--trim-filenames",
    # 通信
    "-N", "--concurrent-fragments", "-r", "--limit-rate",
    "-R", "--retries", "--fragment-retries",
    "--sleep-interval", "--sleep-requests", "--proxy", "--add-headers",
    # サイトごとの指定
    "--extractor-args", "--video-password",
})
# 拒否するときに、代わりに cookie プロファイルを使うよう案内するオプション
LOGIN_OPTIONS = frozenset({
    "--cookies", "--cookies-from-browser",
    "-u", "--username", "-p", "--password", "-2", "--twofactor",
    "-n", "--netrc", "--netrc-location", "--netrc-cmd",
})


class InvalidOptionsError(ValueError):
    """yt-dlp へ渡せない指定 (許可されていないオプション、書き方の誤り)。"""


def _rejected(token: str) -> InvalidOptionsError:
    """拒否の理由。値が含まれうる部分 (= 以降、短い形の 3 文字目以降) は出さない。"""
    if token == "--" or not token.startswith("-") or token == "-":
        return InvalidOptionsError(
            "options contains a value that does not belong to any option.")
    name = token.split("=", 1)[0] if token.startswith("--") else token[:2]
    if name in ALLOWED_FLAGS or name in ALLOWED_WITH_VALUE:
        return InvalidOptionsError(
            f"Option {name} is written in an unsupported form. "
            "Separate options and values with spaces.")
    hint = " Use auth_profile (cookie login) instead." if name in LOGIN_OPTIONS else ""
    return InvalidOptionsError(f"Option {name} is not allowed.{hint}")


def split_options(options: list[str]) -> list[list[str]]:
    """オプションごとに、名前と値の組 ([名前] / [名前, 値] / [名前=値]) へ分ける。

    許可されていない指定があれば InvalidOptionsError。値を取るオプションの直後の語は、
    "-" で始まっていても値として扱う (yt-dlp の読み方と同じ)。
    """
    if not isinstance(options, list) or not all(isinstance(o, str) for o in options):
        raise InvalidOptionsError("options must be a list of strings.")
    groups: list[list[str]] = []
    i = 0
    while i < len(options):
        token = options[i]
        name, eq, _ = token.partition("=")
        if token in ALLOWED_FLAGS:
            size = 1
        elif token in ALLOWED_WITH_VALUE:
            size = 2
            if i + 1 >= len(options):
                raise InvalidOptionsError(f"Option {token} requires a value.")
        elif eq and name.startswith("--") and name in ALLOWED_WITH_VALUE:
            size = 1
        else:
            raise _rejected(token)
        groups.append(options[i:i + size])
        i += size
    return groups


def check_options(options: list[str]) -> None:
    """許可されていない指定が含まれていれば InvalidOptionsError。"""
    split_options(options)


def check_url(url: object) -> None:
    """URL が yt-dlp にオプションとして読まれる形なら InvalidOptionsError。"""
    if isinstance(url, str) and url.startswith("-"):
        raise InvalidOptionsError("url must not start with '-'.")


def without_flag(options: list[str], flag: str) -> list[str]:
    """値を取らないオプション `flag` を取り除く。同じ文字列の値は残す。

    語の一致だけで取り除くと、値が消えて後ろの語の区切りがずれ、
    値だった語がオプションとして働いてしまう。
    """
    return [t for group in split_options(options) if group != [flag] for t in group]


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
