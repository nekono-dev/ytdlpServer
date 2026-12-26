"""タグの指すコミットが main の本線にあるかを確かめる。無ければ失敗にし、Release を作らせない。

使い方: python services/windows/tools/check_tag.py <タグ>
本線は、main を先頭から 1 つ目の親だけでたどったもの。取り込まれた側の枝のコミットは含まない。
GitHub Actions のタグの条件は、コミットの位置を見ない。
"""
from __future__ import annotations

import subprocess
import sys


def git(*args: str, cwd: str | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def on_main_line(tag: str, main: str = "origin/main", cwd: str | None = None) -> bool:
    commit = git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}", cwd=cwd).strip()
    return commit in git("rev-list", "--first-parent", main, cwd=cwd).split()


if __name__ == "__main__":
    if not on_main_line(sys.argv[1]):
        sys.exit(f"ERROR: タグ {sys.argv[1]} は main の本線のコミットを指していません。Release を作りません。")
    print(f"OK: {sys.argv[1]} は main の本線にあります。")
