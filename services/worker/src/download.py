# https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/YoutubeDL.py
import hashlib
import os
import re
import shutil
import unicodedata
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import cookies
import file_names
import files
import progress
import site_modules
import ytdlp_process

SAVEDIR = Path(os.environ.get("DOWNLOAD_DIR", "/download"))
COPY_TIMEOUT = int(os.environ.get("COPY_TIMEOUT", "120"))
VIDEO_EXTS = {"avi", "flv", "mkv", "mov", "mp4", "webm"}
AUDIO_EXTS = {"aac", "alac", "flac", "m4a", "mp3", "opus", "vorbis", "wav"}

# ファイル名の上限は 255 バイト。連番と、yt-dlp が付ける拡張子や途中のファイルの印の分を空ける
MAX_NAME_BYTES = 200


# 状況の一覧にそのまま出る文。英語の対訳は services/web/src/en.js
DESTINATION_UNAVAILABLE = (
    "ERROR: 保存先のフォルダを使えません。接続と、書き込みの権限を確かめてください。")


# 再実行で、前のファイルを置き換えられなかったとき
REPLACE_FAILED = (
    "ERROR: 前のファイルを置き換えられませんでした。ファイルを使っているアプリを閉じてから、もう一度実行してください。")


class InvalidDestinationError(ValueError):
    """保存先が DOWNLOAD_DIR の外を指している。"""


def output_target(job: dict[str, Any]) -> tuple[Path, str]:
    """ジョブの保存先ディレクトリ (作成する) と、連番を付ける前のファイル名を返す。

    保存先が DOWNLOAD_DIR の外になる場合は、作成せずに InvalidDestinationError。
    シンボリックリンクは解決しない (配下のリンクは運用者が置いたものとして許す)。
    """
    savedir = job.get("savedir") or ""
    root = Path(os.path.normpath(SAVEDIR))
    dest_dir = Path(os.path.normpath(root / unicodedata.normalize("NFC", savedir)))
    if not dest_dir.is_relative_to(root):
        msg = f"invalid savedir (outside of the download directory): {savedir!r}"
        raise InvalidDestinationError(msg)
    Path.mkdir(dest_dir, parents=True, exist_ok=True)

    safe_name = job.get("filename")
    if isinstance(safe_name, list):
        safe_name = "".join(str(x) for x in safe_name)
    # Ensure we never pass None into unicodedata.normalize
    safe_name = str(safe_name or "")
    safe_name = unicodedata.normalize("NFC", safe_name)
    safe_name = re.sub(r'[\\/¥:*?"<>|]', "_", safe_name)
    safe_name = re.sub(r"\s+", " ", safe_name.replace("\u3000", " ")).strip()
    safe_name = safe_name.encode()[:MAX_NAME_BYTES].decode(errors="ignore").rstrip()
    # 空の場合は job_id を使う
    return dest_dir, file_names.file_name(dest_dir, safe_name) or file_names.file_name(dest_dir, str(job.get("id")))


def rerun_dir(dest_dir: Path, job_id: str) -> Path:
    """再実行で取得する一時フォルダ。保存先の中に置き、移動を名前の付け替えで済ませる。名前は短くする。"""
    return dest_dir / f".rerun-{hashlib.sha1(job_id.encode(), usedforsecurity=False).hexdigest()[:8]}"


def replace_files(work_dir: Path, dest_dir: Path) -> None:
    """work_dir のファイルを、保存先の同じ名前のファイルと置き換える。

    大きいもの (動画) から移す。再生中などで置き換えられないときに、ほかのファイルも変えずに済むようにする。
    """
    for src in sorted(work_dir.iterdir(), key=lambda p: -p.stat().st_size):
        files.replace(src, dest_dir / src.name)


def run_yt_dlp(
        job: dict[str, Any],
        on_process_start: Any = None,
        on_progress: Any = None) -> tuple[bool, str]:
    """yt-dlp を実行する。

    `on_process_start` が渡されれば、起動した `subprocess.Popen` を渡して呼ぶ。
    停止の指示 (SIGTERM 等) を子プロセスへ転送するために、呼び出し側 (worker_run.py) が
    そのプロセスへ signal を送れるようにする。
    `on_progress` が渡されれば、実行中の進み具合を渡して呼ぶ。
    """
    url, module_options = site_modules.apply(job.get("url"), job.get("module"))
    # 送られた URL に付いたオプションは、解析で変わった後の URL の保存にも付ける
    _, sent_options = site_modules.apply(job.get("module_url"), job.get("module"))
    if sent_options != module_options:
        module_options = [*sent_options, *module_options]
    options = [*module_options, *(job.get("options") or [])]
    try:
        dest_dir, base_name = output_target(job)
    except file_names.NameTooLongError as e:
        return False, str(e)
    except OSError as e:
        print("ERROR: destination unavailable:", e)
        return False, DESTINATION_UNAVAILABLE
    # 競合回避で選んだ名前 (output_name) があれば、再実行でも同じ名前を使う
    base_name = job.get("output_name") or base_name
    print("INFO: Filename: ", base_name)

    # 再実行は一時フォルダに取得し、成功してから置き換える (失敗しても前のファイルが残る)
    work_dir = rerun_dir(dest_dir, str(job.get("id"))) if job.get("overwrite") else None
    if work_dir is None:
        return _download(job, url, options, dest_dir / base_name, on_process_start, on_progress)
    try:
        shutil.rmtree(work_dir, ignore_errors=True)  # 途中で止まったときの残り
        work_dir.mkdir()
        ok, output = _download(job, url, options, work_dir / base_name, on_process_start, on_progress)
        if ok:
            replace_files(work_dir, dest_dir)
        return ok, output
    except PermissionError as e:
        print("ERROR: failed to replace the previous file:", e)
        return False, REPLACE_FAILED
    except OSError as e:
        print("ERROR: destination unavailable:", e)
        return False, DESTINATION_UNAVAILABLE
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def _download(
        job: dict[str, Any], url: str, options: list, target: Path,
        on_process_start: Any = None, on_progress: Any = None) -> tuple[bool, str]:
    """target (拡張子を除いたパス) へ yt-dlp で取得する。"""
    # 直接配置方式: 出力先に yt-dlp が直接出力する。拡張子は yt-dlp に決定させる
    # 題名の中の % は、yt-dlp の書式として読まれないように重ねる
    outtmpl = str(target).replace("%", "%%") + ".%(ext)s"

    try:
        # auth_profile 指定時は cookie の一時コピーを渡し、更新分はストアへ書き戻す
        with cookies.cookie_file(job.get("auth_profile")) as cookie_path, \
                (progress.Tracker(on_progress) if on_progress else nullcontext()) as tracker:
            cookie_opts = ["--cookies", cookie_path] if cookie_path else []
            cmd = ytdlp_process.command(
                [*(tracker.args() if tracker else ["--no-progress"]), *cookie_opts], options,
                ["-o", outtmpl, "--no-playlist", url])
            print("INFO: Running yt-dlp:", " ".join(cookies.mask_command(cmd)))
            proc = ytdlp_process.start(cmd)
            if on_process_start is not None:
                on_process_start(proc)
            stdout, stderr = ytdlp_process.communicate(proc, tracker.feed if tracker else None)
        if proc.returncode != 0:
            print("ERROR: yt-dlp failed (rc=", proc.returncode, "):", stderr)
            return False, stderr or stdout or f"yt-dlp exited with {proc.returncode}"
        print("INFO: yt-dlp succeeded for:", url)
    except cookies.ProfileNotFoundError as e:
        print("ERROR:", e)
        return False, str(e)
    except FileNotFoundError:
        print(ytdlp_process.NOT_FOUND)
        return False, ytdlp_process.NOT_FOUND
    except OSError as e:
        print("ERROR: Unexpected error running yt-dlp:", e)
        return False, f"ERROR: {e}"

    # 旧二段階方式（tmp -> copy）は無効化。実行成功をそのまま成功として返す。
    return True, stdout
