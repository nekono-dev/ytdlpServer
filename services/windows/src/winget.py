"""winget (Windows 標準のパッケージ管理) で、yt-dlp・ffmpeg・deno を入れる・更新する・消す。"""
from __future__ import annotations

import os
import re
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

# 先頭のものを入れる。残りは、利用者が自分で入れていれば使う
PACKAGES = {"yt_dlp": ("yt-dlp.yt-dlp",),
            "ffmpeg": ("Gyan.FFmpeg.Essentials", "Gyan.FFmpeg", "yt-dlp.FFmpeg"),
            "deno": ("DenoLand.Deno",)}
SUFFIX = ".exe" if os.name == "nt" else ""
TIMEOUT, SHOW_TIMEOUT = 1800, 120
QUIET = ("--source", "winget", "--accept-source-agreements", "--disable-interactivity")
CHANGE = ("--accept-package-agreements", "--skip-dependencies")
NO_UPDATE, MODIFIED, NOT_FOUND = 0x8A15002B, 0x8A150057, 0x8A150014
REASONS = {0x8A150102: "ほかのインストールが進んでいます。終わってから、もう一度試してください。",
           0x8A15003A: "この PC では、winget の使用が禁止されています。",
           0x8A15010F: "この PC では、winget の使用が禁止されています。",
           NOT_FOUND: "winget に見つかりません。"}
UPDATING = threading.RLock()   # 入れ替えの間、持つ。途中でプロセスを終えないため


class WingetError(Exception):
    """できなかった理由。"""


class InUseError(WingetError):
    """yt-dlp が動いている。"""


class NoUpdateError(WingetError):
    """winget に新しい版が無い。"""


# ---- 置き場 ----------------------------------------------------------------
def _roots() -> list[Path]:
    """winget が置くフォルダ。利用者だけのものと、PC 全体のもの。"""
    return [Path(base) / tail for name, tail in (("LOCALAPPDATA", "Microsoft/WinGet/Packages"),
                                                 ("ProgramFiles", "WinGet/Packages"))
            if (base := os.environ.get(name))]


def find(key: str) -> str:
    """winget で入れた exe。無ければ空文字。PATH は、入れた後もこのプロセスでは古いままなので使わない。"""
    name = f"{key.replace('_', '-')}{SUFFIX}"
    for package in PACKAGES[key]:
        for root in _roots():
            for folder in sorted(root.glob(f"{package}_*")):
                if found := next((p for p in sorted(folder.rglob(name)) if p.is_file()), None):
                    return str(found)
    return ""


def _inside(path: str, root: Path) -> str:
    """root の中のフォルダの名前。中になければ空文字。winget が作る近道 (Links) も、行き先で見分ける。"""
    real, base = (os.path.normcase(os.path.realpath(p)) for p in (path, root))
    if not real.startswith(base + os.sep):
        return ""
    return os.path.realpath(path)[len(base) + 1:].split(os.sep)[0]


def package_of(path: str) -> str:
    """winget で入れた exe なら、その名前 (例: yt-dlp.yt-dlp)。違えば空文字。"""
    return next((name.split("_")[0] for root in _roots() if path and (name := _inside(path, root))), "")


def needs_admin(path: str) -> bool:
    """更新に管理者の権限が要るか。"""
    return bool(path) and not any(_inside(path, root) for root in _roots()[:1])


# ---- winget の実行 ---------------------------------------------------------
def executable() -> str:
    """winget の場所。無ければ空文字。"""
    if os.name != "nt":
        return ""
    folders = [Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WindowsApps",
               *(Path(p.strip('"')) for p in os.environ.get("PATH", "").split(os.pathsep) if p)]
    # winget.exe は Store のアプリへの近道で、普通のファイルとしては読めない
    return next((str(f / "winget.exe") for f in folders if f.is_absolute() and os.path.lexists(f / "winget.exe")), "")


def run(cmd: list[str], timeout: float) -> tuple[int, str, str]:
    """窓を出さずに動かす。時間を過ぎたら止める。"""
    import ytdlp_process  # noqa: PLC0415 (設定を読むだけのときは要らない)
    proc = ytdlp_process.start(cmd)
    timer = threading.Timer(timeout, ytdlp_process.stop, (proc, 5))
    timer.start()
    try:
        out, err = ytdlp_process.communicate(proc)
    finally:
        timer.cancel()
    return proc.returncode, out or "", err or ""


def _winget(*args: str, timeout: float = TIMEOUT) -> tuple[int, list[str]]:
    """終了コードと、出力の行。進み具合の表示は除く。"""
    if not (exe := executable()):
        msg = "winget が見つかりません。"
        raise WingetError(msg)
    try:
        code, out, _ = run([exe, *args], timeout)
    except OSError as e:
        msg = f"winget を動かせません: {e}"
        raise WingetError(msg) from e
    lines = [x.strip() for x in re.split(r"[\r\n]+", out)]
    return code & 0xFFFFFFFF, [x for x in lines if x and not re.fullmatch(r"[-\\|/]|.*[█▒].*", x)]


def latest(package: str) -> str:
    """winget にある最新の版。"""
    code, lines = _winget("show", "--id", package, "--exact", "--versions", *QUIET, timeout=SHOW_TIMEOUT)
    # 区切りの線の下に、新しい順に並ぶ
    line = next((i for i, x in enumerate(lines) if re.fullmatch(r"-{3,}", x)), len(lines))
    if code or not lines[line + 1:]:
        msg = f"winget show failed: 0x{code:08X} {lines[-1:]}"
        raise WingetError(msg)
    return lines[line + 1]


def _change(command: str, package: str, *extra: str) -> int:
    target = ("--product-code", package) if command == "uninstall" else ("--id", package, "--exact", *CHANGE)
    code, lines = _winget(command, *target, *extra, *QUIET)
    print(f"INFO: winget {command} {package}: 0x{code:08X}", " / ".join(lines[-4:]))
    if code == MODIFIED and "--force" not in extra:   # yt-dlp.exe -U などで、winget の外で入れ替わっている
        return _change(command, package, *extra, "--force")
    if code == NOT_FOUND and command == "upgrade":
        # ffmpeg は winget で入れても、upgrade では「入っていない」とされる。install を重ねると新しい版に入れ替わる
        return _change("install", package, "--scope", "user")
    if code and code != NO_UPDATE:
        raise WingetError(REASONS.get(code) or f"{lines[-1] if lines else '途中で止まりました。'} (0x{code:08X})")
    return code


# ---- 入れ替え --------------------------------------------------------------
def in_use(path: str) -> bool:
    """yt-dlp が動いているか、起動するところか。ffmpeg と deno は yt-dlp が動かすので、見なくてよい。"""
    if os.name != "nt" or not path:
        return False
    import exe_lock  # noqa: PLC0415 (Windows でしか読み込めない)
    with exe_lock.exclusive(wait=False) as mine:
        return not mine or exe_lock.in_use(path)


@contextmanager
def idle(*running: str) -> Iterator[None]:
    """yt-dlp が動いていないことを確かめ、終わるまで起動を待たせる。続けて行うものは、外側でまとめて囲める。"""
    import ytdlp_process  # noqa: PLC0415
    with UPDATING, ytdlp_process.exclusive():
        if any(in_use(path) for path in running):
            msg = "使用中です。ダウンロードが終わってから、もう一度試してください。"
            raise InUseError(msg)
        yield


def files_of(key: str, path: str) -> list[Path]:
    """winget 版に置き換えるときに消すもの。"""
    if not path:
        return []
    exe = Path(path) / f"ffmpeg{SUFFIX}" if key == "ffmpeg" and Path(path).is_dir() else Path(path)
    extra = [exe.with_name(f"ffprobe{SUFFIX}")] if key == "ffmpeg" else []
    return [p for p in (exe, *extra) if os.path.lexists(p)]


def install(key: str, old: str, *running: str) -> list[Path]:
    """winget から入れ、使えると分かってから old を消す。消せなかったものを返す。

    running は、動いていてはいけない yt-dlp の場所。
    """
    with idle(*running, old):
        try:
            _change("install", PACKAGES[key][0], "--scope", "user")
        except WingetError:
            if not find(key):
                raise
        if not find(key):
            msg = "インストールされましたが、場所が分かりません。"
            raise WingetError(msg)
        left = []
        for path in files_of(key, old):
            try:
                path.unlink()
                print("INFO: removed:", path)
            except OSError as e:
                print("WARNING: could not remove:", path, e)
                left.append(path)
        return left


def upgrade(path: str, *running: str) -> None:
    """winget で入れた exe を新しくする。"""
    with idle(*running, path):
        if _change("upgrade", package_of(path)) == NO_UPDATE:
            msg = "winget には、まだ新しい版がありません。"
            raise NoUpdateError(msg)


def uninstall(path: str, *running: str) -> None:
    """winget で入れた exe を消す。"""
    # 置き場のフォルダの名前で指定する。ffmpeg は、--id では「入っていない」とされる
    name = next(name for root in _roots() if (name := _inside(path, root)))
    with idle(*running, path):
        _change("uninstall", name)
        if Path(path).exists():
            msg = "アンインストールしましたが、ファイルが残っています。"
            raise WingetError(msg)
