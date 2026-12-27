"""ジョブ 1 件の取得・実行・記録。使う前に、起動する側が redis_client を入れる。"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from typing import TYPE_CHECKING, Any

import redis

import cookies
import file_names
import jobs
import push_events
import site_modules
import ytdlp_process
from download import (
    DESTINATION_UNAVAILABLE,
    InvalidDestinationError,
    output_target,
    run_yt_dlp,
)
from ytdlp_options import check_options, check_url

if TYPE_CHECKING:
    from collections.abc import Callable

REDIS_TTL = int(os.environ.get("REDIS_TTL", str(30 * 24 * 60 * 60)))
RETRY_COUNT = int(os.environ.get("RETRY_COUNT", "5"))
LEASE_TTL = int(os.environ.get("LEASE_TTL", "60"))
HEARTBEAT_INTERVAL = int(os.environ.get("HEARTBEAT_INTERVAL", "10"))
STOP_GRACE = int(os.environ.get("STOP_GRACE", "20"))

redis_client: redis.Redis | None = None


def record_failure(
        key: str, auth_profile: str | None, output: str,
        url: str | None = None) -> str:
    """失敗を記録する。ログイン要求なら error_code を付け、cookie を失効扱いにする。"""
    failed_count = 0
    try:
        failed_count = redis_client.hincrby(key, "failed_count", 1)
    except Exception:
        print("ERROR: Failed to increment failed_count for", key)

    extra: dict[str, Any] = {
        "error": output, "failed_at": str(time.time()), "error_code": "",
        "login_url": ""}
    if cookies.classify_login_required(output):
        extra["error_code"] = "login_required"
        # プロファイルの無いジョブは、URL に対応するプロファイルへ案内する
        profile = auth_profile or cookies.resolve_profile(url)
        extra["login_url"] = cookies.login_url(profile, url) or ""
        if auth_profile:
            cookies.mark_expired(redis_client, auth_profile)
        print("WARNING: login required. profile:", auth_profile or "(none)")
    new_key = jobs.update_status(redis_client, key, "failed", extra, REDIS_TTL)
    # 自動の再試行が残っている間は知らせない。ログイン要求は、ログインするまで再試行しないので知らせる
    if extra["error_code"] == "login_required":
        push_events.add_for_job(redis_client, "login", new_key)
    elif failed_count >= RETRY_COUNT:
        push_events.add_for_job(redis_client, "failed", new_key)
    return new_key


def _load_job_from_hash(key: str) -> dict[str, Any]:
    data = redis_client.hgetall(key) or {}
    return {
        "url": data.get("url", ""),
        "options": json.loads(data.get("options", "[]") or "[]"),
        "savedir": data.get("savedir", ""),
        "filename": data.get("filename", ""),
        "auth_profile": data.get("auth_profile", ""),
        "module": json.loads(data.get("module") or "null"),  # 前の版の記録には無い
        "module_url": data.get("module_url", ""),
        "output_name": data.get("output_name", ""),
        "overwrite": data.get("overwrite") == "1",
        "id": key.split(":")[-1],
    }


def _execute(
        job: dict[str, Any],
        stop_requested: threading.Event,
        on_progress: Callable[[dict], None] | None = None) -> tuple[str, str]:
    """yt-dlp を実行する。停止指示が来たら子プロセスを止めて中断扱いにする。"""
    proc_holder: dict[str, subprocess.Popen] = {}
    result_box: dict[str, tuple[bool, str]] = {}

    def on_start(proc: subprocess.Popen) -> None:
        proc_holder["proc"] = proc
        if stop_requested.is_set():   # 起動する前に停止を指示されていた
            ytdlp_process.stop(proc, STOP_GRACE)

    def runner() -> None:
        result_box["result"] = run_yt_dlp(job, on_process_start=on_start, on_progress=on_progress)

    t = threading.Thread(target=runner)
    t.start()
    while t.is_alive():
        if stop_requested.wait(timeout=0.3):
            break

    if stop_requested.is_set():
        proc = proc_holder.get("proc")
        if proc is not None:
            ytdlp_process.stop(proc, STOP_GRACE)
        t.join()
        return "interrupted", "stopped by signal (SIGTERM/SIGINT)"

    t.join()
    ok, output = result_box["result"]
    return ("completed", output) if ok else ("failed", output)


def _heartbeat_loop(
        worker_id: str, finished: threading.Event,
        stop_requested: threading.Event) -> None:
    """リースを更新し続ける。更新できない状態が LEASE_TTL 続いたら、実行中のジョブを
    停止指示があった場合と同じ扱いにして中止する(W25: 同時実行の防止)。
    リースが切れた後は、dispatcher が別 worker にジョブを渡しうるため。
    """
    last_success = time.time()
    while not finished.is_set():
        try:
            jobs.renew_lease(redis_client, worker_id, LEASE_TTL)
            last_success = time.time()
        except Exception as e:
            print("WARNING: Failed to renew lease:", e)
            if time.time() - last_success >= LEASE_TTL and not stop_requested.is_set():
                print(
                    "WARNING: Lease could not be renewed for", LEASE_TTL,
                    "seconds — stopping current job")
                stop_requested.set()
        finished.wait(HEARTBEAT_INTERVAL)


def run_once(worker_id: str, stop_requested: threading.Event) -> int:
    key: str | None = None
    job: dict[str, Any] | None = None

    try:
        key = jobs.take_retryable_failed(redis_client, RETRY_COUNT, worker_id)
        if key:
            job = _load_job_from_hash(key)
            print("INFO: Retrying failed job:", key)
        else:
            raw = jobs.take_from_queue(redis_client, worker_id)
            if raw is None:
                print("INFO: No job found in queue or retryable failed jobs; exiting")
                return 0
            try:
                job = json.loads(raw)
            except Exception:
                print("ERROR: Failed to parse job JSON:", raw)
                jobs.discard_processing(redis_client, worker_id, raw)
                return 0
            jid = job.get("id")
            if not isinstance(jid, str) or not jid.strip():
                print("ERROR: Failed to get id")
                jobs.discard_processing(redis_client, worker_id, raw)
                return 0
            key = jobs.commit_from_processing(
                redis_client, worker_id, jid, job, REDIS_TTL)
            print("INFO: Pulled job from queue:", key)
    except redis.RedisError as e:
        print("ERROR: Redis error while acquiring job:", e)
        return 1

    if stop_requested.is_set():
        # 取得直後に停止指示が来ていた場合も、実行せず中断扱いに戻す
        if jobs.is_owner(redis_client, key, worker_id):
            jobs.mark_interrupted(
                redis_client, key, consume_retry=False,
                reason="stopped before execution", ttl=REDIS_TTL)
        return 0

    try:
        # API でも検査しているが、許可リストの導入前に積まれたジョブが残っていることがある
        check_url(job.get("url"))
        check_options(job.get("options") or [])
        if job.get("module") is not None:
            site_modules.check(job["module"])
    except ValueError as e:
        print("ERROR:", e)
        record_failure(key, job.get("auth_profile"), str(e), job.get("url"))
        return 0

    if not job.get("output_name") or job.get("overwrite"):
        # 保存先の同名ファイルと競合しない名前を選び、再実行でも使えるよう記録する
        try:
            dest_dir, base_name = output_target(job)
        except (InvalidDestinationError, file_names.NameTooLongError) as e:
            print("ERROR:", e)
            record_failure(key, job.get("auth_profile"), str(e), job.get("url"))
            return 0
        except OSError as e:
            # NAS につながらないなど。記録しないと、理由が分からないまま再実行を繰り返す
            print("ERROR: destination unavailable:", e)
            record_failure(key, job.get("auth_profile"), DESTINATION_UNAVAILABLE, job.get("url"))
            return 0
        job_id = key.split(":")[-1]
        if job.get("overwrite"):
            job["output_name"] = job.get("output_name") or base_name
            jobs.hold_output_name(redis_client, dest_dir, job["output_name"], job_id, REDIS_TTL)
        else:
            job["output_name"] = jobs.reserve_output_name(
                redis_client, dest_dir, base_name, job_id, REDIS_TTL)
        redis_client.hset(key, "output_name", job["output_name"])

    status, output = _execute(
        job, stop_requested,
        lambda value: jobs.record_progress(redis_client, key, worker_id, value))

    if not jobs.is_owner(redis_client, key, worker_id):
        # dispatcher に回収され、既に別の worker の所有になっている
        print("WARNING: Lost ownership of job (reclaimed); not recording result:", key)
        return 0

    if status == "interrupted":
        jobs.mark_interrupted(
            redis_client, key, consume_retry=False, reason=output, ttl=REDIS_TTL)
        print("INFO: Job interrupted by stop signal; will retry (no retry consumed)")
        return 0
    if status == "completed":
        done = jobs.update_status(
            redis_client, key, "completed",
            {"completed_at": str(time.time()), "output": output}, REDIS_TTL)
        push_events.add_for_job(redis_client, "completed", done)
        print("INFO: Job completed; exiting")
        return 0

    record_failure(key, job.get("auth_profile"), output, job.get("url"))
    print("INFO: Job failed; exiting")
    return 0


def run(worker_id: str, stop_requested: threading.Event) -> int:
    """リース (生存の印) を保ちながら、1 件だけ実行する。戻り値は終了コード。"""
    finished = threading.Event()
    jobs.acquire_lease(redis_client, worker_id, LEASE_TTL)
    hb_thread = threading.Thread(
        target=_heartbeat_loop, args=(worker_id, finished, stop_requested),
        daemon=True)
    hb_thread.start()

    try:
        return run_once(worker_id, stop_requested)
    except Exception as e:
        print("ERROR: Unexpected error in worker:", e)
        return 1
    finally:
        finished.set()
        jobs.release_lease(redis_client, worker_id)
        hb_thread.join(timeout=2)
