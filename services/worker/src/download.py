# https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/YoutubeDL.py
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

import cookies
import file_names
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


def run_yt_dlp(
        job: dict[str, Any],
        on_process_start: Any = None) -> tuple[bool, str]:
    """yt-dlp を実行する。

    `on_process_start` が渡されれば、起動した `subprocess.Popen` を渡して呼ぶ。
    停止の指示 (SIGTERM 等) を子プロセスへ転送するために、呼び出し側 (worker_run.py) が
    そのプロセスへ signal を送れるようにする。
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

    # 直接配置方式: 最終保存先に yt-dlp が直接出力する。拡張子は yt-dlp に決定させる
    # 題名の中の % は、yt-dlp の書式として読まれないように重ねる
    outtmpl = str(dest_dir / base_name).replace("%", "%%") + ".%(ext)s"

    try:
        # auth_profile 指定時は cookie の一時コピーを渡し、更新分はストアへ書き戻す
        with cookies.cookie_file(job.get("auth_profile")) as cookie_path:
            cookie_opts = ["--cookies", cookie_path] if cookie_path else []
            cmd = ytdlp_process.command(
                ["--no-progress", *cookie_opts], options,
                ["-o", outtmpl, "--no-playlist", url])
            print("INFO: Running yt-dlp:", " ".join(cookies.mask_command(cmd)))
            proc = ytdlp_process.start(cmd)
            if on_process_start is not None:
                on_process_start(proc)
            stdout, stderr = ytdlp_process.communicate(proc)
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
