"""GitHub の main の最新コミットと、その CI の結果を調べる。認証は使わない。"""
from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.parse
import urllib.request

TIMEOUT = 30
# テストだけで使う。GitHub の代わりに見る場所
TEST_GIT_URL = os.environ.get("SELF_UPDATE_TEST_GIT_URL", "")
TEST_API_URL = os.environ.get("SELF_UPDATE_TEST_API_URL", "")


class GithubError(Exception):
    """GitHub に確かめられなかった。次の間隔で確かめ直す。"""


def parse_origin(url: str) -> tuple[str, str]:
    """origin の URL から、持ち主とリポジトリ名を得る。HTTPS と SSH の形に対応する。"""
    pattern = r"(?:https://(?:[^@/]+@)?github\.com/|(?:ssh://)?git@github\.com[:/])([\w.-]+)/([\w.-]+?)(?:\.git)?/?"
    found = re.fullmatch(pattern, url.strip())
    if not found:
        # URL には認証情報が入りうるため、そのまま出さない
        msg = "origin が GitHub のリポジトリではありません"
        raise GithubError(msg)
    return found[1], found[2]


def git_url(owner: str, repo: str) -> str:
    return TEST_GIT_URL or f"https://github.com/{owner}/{repo}.git"


def latest_commit(owner: str, repo: str) -> str:
    try:
        out = subprocess.run(
            ["git", "ls-remote", git_url(owner, repo), "refs/heads/main"],  # noqa: S607
            capture_output=True, text=True, timeout=TIMEOUT, check=True,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}).stdout.split()
    except subprocess.CalledProcessError as e:
        raise GithubError(e.stderr.strip()) from None
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GithubError(str(e)) from None
    if not out:
        msg = "main ブランチがありません"
        raise GithubError(msg)
    return out[0]


def ci_result(owner: str, repo: str, commit: str) -> str:
    """main への push で動いた ci.yml の結果。success / failed / pending (終わっていないか、始まっていない)。"""
    query = urllib.parse.urlencode({"head_sha": commit, "branch": "main", "event": "push"})
    base = TEST_API_URL or "https://api.github.com"
    request = urllib.request.Request(  # noqa: S310
        f"{base}/repos/{owner}/{repo}/actions/workflows/ci.yml/runs?{query}",
        headers={"User-Agent": "ytdlpServer-updater", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
            runs = json.load(response)["workflow_runs"]
    except (OSError, ValueError, KeyError) as e:
        raise GithubError(str(e)) from None
    if not runs or runs[0]["status"] != "completed":
        return "pending"
    return "success" if runs[0]["conclusion"] == "success" else "failed"
