"""API の本体。読み込むだけでは何も始めない。使う前に、起動する側が redis_client を入れる。"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

import redis
from flask import Flask, Response, jsonify, request, send_from_directory

import cookies
import file_names
import intakes
import job_status
import probe
import push
import push_events
import relogin
import site_modules
import site_settings
import thumbnails
import ytdlp_process
from ytdlp_options import check_options, check_url

app = Flask(__name__)
app.json.ensure_ascii = False

# Debug mode: if set (any non-empty value), allow startup without Redis
DEBUG_MODE = bool(os.environ.get("DEBUG"))
# 解析を待たない依頼 ("async": true) を、同時に解析する数
INTAKE_WORKERS = int(os.environ.get("INTAKE_WORKERS", "2"))
EXECUTOR = ThreadPoolExecutor(max_workers=INTAKE_WORKERS, thread_name_prefix="intake")
THUMBNAILS = thumbnails.Thumbnails()
# 予約の一覧の先頭を取り出す処理どうしが重ならないようにする (取り出すのは api のプロセスだけ)
REQUESTS_LOCK = threading.Lock()

QUEUE_PREFIX_BASE = "ytdlp:queue"
REQUESTS_PREFIX_BASE = "ytdlp:requests"
FAILED_REQUESTS_KEY = f"{REQUESTS_PREFIX_BASE}:failed"
JOBS_PREFIX_BASE = "ytdlp:jobs"
EVENTS_CHANNEL = "ytdlp:events"

redis_client: redis.Redis | None = None


class ParameterError(Exception):
    def __init__(self: Exception, message: str = "Invalid request.") -> None:
        super().__init__(message)
        self.message = message


def parse_savedir(savedir: object) -> str | None:
    if savedir is None:
        return None
    if not isinstance(savedir, str):
        raise ParameterError
    savedir = unicodedata.normalize("NFC", savedir)
    savedir = re.sub(r'[\\/¥:*?"<>|]', "_", savedir)
    savedir = re.sub(r"\s+", " ", savedir.replace("\u3000", "")).strip()
    if savedir in (".", ".."):
        # 置き換えずに拒否する (黙って別名で保存すると、保存場所を取り違えるため)
        raise ParameterError("savedir must not be '.' or '..'")
    folder = file_names.folder_name(savedir)
    if savedir and not folder:
        raise ParameterError("savedir must not be only dots")
    return folder


def parse_namefield(namefield: object) -> str | None:
    if namefield is not None and not isinstance(namefield, str):
        raise ParameterError
    if isinstance(namefield, str) and namefield.strip() == "":
        return None
    return namefield


def parse_options(raw_options: object) -> list[str]:
    """空白区切りの 1 つの文字列を分ける。許可リストに無いオプションは受け付けない。"""
    if raw_options is None:
        return []
    if not isinstance(raw_options, str):
        # Strict API: options must be string
        raise ParameterError
    options = raw_options.split()
    try:
        check_options(options)
    except ValueError as e:
        raise ParameterError(str(e)) from None
    return options


def parse_module(raw: object) -> dict | None:
    """base64 にした JSON を読む。省略か空なら None (標準のモジュールを使う)。"""
    try:
        return site_modules.decode(raw)
    except ValueError as e:
        raise ParameterError(str(e)) from None


def parse_request(
        form: dict) -> tuple[str, list, str | None, str | None, str | None, dict | None]:
    if not isinstance(form, dict):
        raise ParameterError

    url = form.get("url")
    savedir = parse_savedir(form.get("savedir"))
    namefield = parse_namefield(form.get("namefield"))

    # Validate url
    if not isinstance(url, str) or url.strip() == "":
        raise ParameterError
    # オプションとして読まれる URL は受け付けない
    try:
        check_url(url)
    except ValueError as e:
        raise ParameterError(str(e)) from None

    options = parse_options(form.get("options"))

    auth_profile = form.get("auth_profile")
    if auth_profile == "":
        auth_profile = None
    if auth_profile is not None:
        try:
            auth_profile = cookies.validate_profile(auth_profile)
        except ValueError as e:
            raise ParameterError(str(e)) from None

    return url, options, savedir, namefield, auth_profile, parse_module(form.get("module"))


def parse_async(form: dict) -> bool:
    """解析を待たずに応答するか。"""
    value = form.get("async", False)
    if not isinstance(value, bool):
        raise ParameterError("async must be true or false.")
    return value


def parse_setting(form: object) -> dict:
    """保存する設定を /download と同じ規則で検査し、保存する形 (空は空文字) に揃える。"""
    if not isinstance(form, dict):
        raise ParameterError
    module = parse_module(form.get("module"))
    return {
        "options": " ".join(parse_options(form.get("options"))),
        "savedir": parse_savedir(form.get("savedir")) or "",
        "namefield": parse_namefield(form.get("namefield")) or "",
        **({"module": module} if module else {}),
    }


def probe_jobs(
        url: str,
        options: list,
        savedir: str | None,
        namefield: str | None,
        auth_profile: str | None = None,
        module: dict | None = None) -> list[dict]:
    try:
        return probe.probe_and_build_jobs(
            url, options, savedir, namefield, auth_profile, module=module)
    except RuntimeError as e:
        msg = str(e)
        print("ERROR: probe failed:", msg)
        raise


def add_request(
        url: str,
        options: list,
        savedir: str | None,
        namefield: str | None,
        auth_profile: str | None = None,
        module: dict | None = None) -> None:
    key = f"{REQUESTS_PREFIX_BASE}"
    try:
        payload = json.dumps({
            "url": url,
            "options": options,
            "savedir": savedir,
            "namefield": namefield,
            "auth_profile": auth_profile,
            "module": module,
            },
            ensure_ascii=False)
        redis_client.rpush(key, payload)
        print("INFO: Add Request to Redis.")
    except Exception as e:
        print("WARNING: Failed to push request to Redis:", e)
        raise

def notify(kind: str) -> None:
    """dispatcher (services/worker) へ「再評価せよ」の合図を送る。

    メッセージの内容は使われない (kind は種別のログ用)。通知に失敗しても、
    呼び出し側の処理結果 (ジョブの投入・リトライ) は変えない
    (dispatcher の定期スキャンが取りこぼしを回収するため)。
    """
    if redis_client is None:
        return
    try:
        redis_client.publish(EVENTS_CHANNEL, kind)
    except Exception as e:
        print("WARNING: Failed to publish event:", kind, e)


def job_entries(jobs: list[dict], created_at: float | None = None) -> list[str]:
    """キューに積む形にする。状況の一覧で並べるため、受け付けた時刻を付ける。"""
    stamp = created_at or time.time()
    return [json.dumps({**job, "created_at": stamp}, ensure_ascii=False) for job in jobs]


def push_jobs(jobs: list[dict]) -> int:
    entries = job_entries(jobs)
    if DEBUG_MODE:
        # print entries for debugging
        print(f"DEBUG JOB: {entries}")

    if entries:
        try:
            redis_client.rpush(QUEUE_PREFIX_BASE, *entries)
            print("INFO: Pushed", len(entries), "jobs to Redis.")
        except AttributeError:
            print("WARNING: Redis client is down; not pushing jobs.")
            raise
        except Exception as e:
            print("WARNING: Failed to push jobs to Redis:", e)
            raise
        notify("queued")

    return len(entries)

def login_required_response(
        auth_profile: str | None, reason: str, url: str | None = None,
) -> tuple[dict, int]:
    """ログインが必要なことをユーザへ通知する 401 応答を組み立てる。

    reason: cookie_missing(auth_profile 未指定) / profile_unknown(未登録)
            / cookie_expired(失効)
    """
    messages = {
        "cookie_missing": (
            "ログインが必要なコンテンツです。cookie でログインしたプロファイルを "
            "auth_profile に指定してください。"),
        "profile_unknown": (
            f"プロファイル '{auth_profile}' の cookie が登録されていません。"
            "ログインして cookie を登録してください。"),
        "cookie_expired": (
            f"プロファイル '{auth_profile}' の cookie が無効です。"
            "再ログインして cookie を更新してください。"),
    }
    body = {
        "error": "login_required",
        "reason": reason,
        "auth_profile": auth_profile,
        "message": messages[reason],
        "login_url": cookies.login_url(auth_profile, url),
    }
    print("WARNING: login required:", reason, "profile:", auth_profile)
    return jsonify(body), 401


class ProfileUnavailableError(cookies.LoginRequiredError):
    """指定プロファイルが未登録/失効中で、probe するまでもなくログインが必要。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def require_valid_profile(auth_profile: str | None) -> None:
    if not auth_profile:
        return
    state = cookies.profile_state(redis_client, auth_profile)
    if state != "valid":
        reason = "profile_unknown" if state == "missing" else "cookie_expired"
        raise ProfileUnavailableError(reason)


def select_profile(
        url: str, auth_profile: str | None) -> tuple[str | None, str | None]:
    """使うプロファイルと、ログイン要求時に案内する候補を返す。

    明示指定があればそれを使う。無ければ URL に対応するプロファイルを探し、
    cookie が有効なら使う。未保存・失効中なら cookie なしで解析し、候補として返す
    (ログイン不要のコンテンツは従来どおり取得できるようにするため)。
    """
    if auth_profile:
        return auth_profile, None
    candidate = cookies.resolve_profile(url)
    if candidate and cookies.profile_state(redis_client, candidate) == "valid":
        return candidate, None
    return None, candidate


def login_reason(
        error: cookies.LoginRequiredError,
        auth_profile: str | None,
        candidate: str | None = None) -> tuple[str | None, str]:
    """ログインが必要なプロファイルと理由。使った cookie が効かなかった場合は失効の印を付ける。"""
    if isinstance(error, ProfileUnavailableError):
        return auth_profile, error.reason
    # probe 由来: 使った cookie が効かなかった(失効)か、そもそも使っていない
    if auth_profile:
        cookies.mark_expired(redis_client, auth_profile)
        return auth_profile, "cookie_expired"
    if candidate:
        state = cookies.profile_state(redis_client, candidate)
        return candidate, "profile_unknown" if state == "missing" else "cookie_expired"
    return None, "cookie_missing"


def handle_download(
        url: str,
        options: list,
        savedir: str | None,
        namefield: str | None,
        auth_profile: str | None = None,
        module: dict | None = None) -> tuple[dict, int]:
    jobs: list[dict] = []
    profile, candidate = select_profile(url, auth_profile)
    try:
        require_valid_profile(auth_profile)
        jobs = probe_jobs(url, options, savedir, namefield, profile, module)
    except cookies.LoginRequiredError as e:
        # ログイン要求はサーバ不調ではないため、プロセス再起動は行わない
        return login_required_response(*login_reason(e, profile, candidate), url)
    except RuntimeError as e:
        # yt-dlp の失敗は、更新で直る場合がある。プロセスは再起動せず (E13)、
        # dispatcher に新版の確認を依頼する (頻度は dispatcher 側のクールダウンで
        # 抑えられる)。原因は URL・動画側の問題であることも多い。
        print("ERROR: yt-dlp probe failed:", e)
        if not ytdlp_process.AUTO_UPDATE:
            return jsonify({"message": "yt-dlp probe failed."}), 400
        notify("check_update")
        return jsonify(
            {"message": "yt-dlp probe failed; requested a yt-dlp update check."}), 400
    except ValueError as e:
        print("ERROR: invalid namefield:", e)
        return jsonify({"message": str(e)}), 400
    except Exception as e:
        print("ERROR: unexpected error during probe:", e, " jobs: ",
              json.dumps(jobs, ensure_ascii=False))
        return jsonify({"message": "Internal server error. "}), 500

    try:
        push_jobs(jobs)
    except Exception as e:
        print("ERROR: unexpected error during push jobs: ", e, " jobs: ",
              json.dumps(jobs, ensure_ascii=False))
        return jsonify({"message": "Internal server error."}), 500

    return jsonify({"message": "Request accepted."}), 200


def run_intake(intake_id: str) -> None:
    """受け付けた依頼を解析し、ジョブに変える。失敗したら理由を記録する (EXECUTOR のスレッドで動く)。"""
    try:
        req = intakes.load(redis_client, intake_id)
        if req is None:
            return
        error, code, login_profile = probe_intake(intake_id, req)
    except Exception as e:
        print("ERROR: unexpected error during intake:", intake_id, e)
        error, code, login_profile = "ERROR: サーバの内部でエラーが起きました。", "", None
    if error is None:
        notify("queued")
        return
    try:
        intakes.fail(redis_client, intake_id, error, code, login_profile)
    except Exception as e:
        # 記録は probing のまま残る。次の起動で失敗に変わり、再試行できる
        print("ERROR: failed to record intake failure:", intake_id, e)


def probe_intake(
        intake_id: str, req: dict) -> tuple[str | None, str, str | None]:
    """1 件を解析してジョブを積む。(失敗の理由, 種別, ログインが必要なプロファイル) を返す。成功なら理由は None。"""
    url, options = req["url"], req["options"]
    profile, candidate = select_profile(url, req["auth_profile"])
    try:
        # 許可リストの導入前に保存された予約が移ってくることがある
        check_url(url)
        check_options(options)
        if req["module"] is not None:
            site_modules.check(req["module"])
        require_valid_profile(req["auth_profile"])
        jobs = probe_jobs(url, options, req["savedir"], req["namefield"], profile, req["module"])
    except cookies.LoginRequiredError as e:
        name, _ = login_reason(e, profile, candidate)
        return str(e), "login_required", name
    except RuntimeError as e:
        if ytdlp_process.AUTO_UPDATE:
            notify("check_update")
        return str(e), "", None
    except ValueError as e:
        return f"ERROR: {e}", "", None
    if not jobs:
        return "ERROR: 動画が見つかりませんでした。", "", None
    intakes.finish(redis_client, intake_id, QUEUE_PREFIX_BASE, job_entries(jobs, req["created_at"]))
    print("INFO: Pushed", len(jobs), "jobs to Redis. intake:", intake_id)
    return None, "", None


@app.route("/download", methods=["POST"])
def endpoint() -> tuple[dict, int]:
    # Use module-level helpers to keep this function small

    # endpoint main flow
    form = request.json
    try:
        url, options, savedir, namefield, auth_profile, module = parse_request(form)
        is_async = parse_async(form)
    except ParameterError as e:
        print("Error: Invalid request requested:", e.message)
        return jsonify({"message": e.message}), 400
    if DEBUG_MODE:
        print(
            "DEBUG REQUEST: "
            f"url={url}, options={options}, savedir={savedir}, "
            f"namefield={namefield}, auth_profile={auth_profile}")

    if is_async:
        try:
            intake_id = intakes.add(redis_client, {
                "url": url, "options": options, "savedir": savedir,
                "namefield": namefield, "auth_profile": auth_profile, "module": module})
        except Exception as e:
            print("ERROR: failed to record intake:", e)
            return jsonify({"message": "Internal server error."}), 500
        EXECUTOR.submit(run_intake, intake_id)
        return jsonify({"message": "Request accepted.", "id": intake_id}), 202

    return handle_download(url, options, savedir, namefield, auth_profile, module)


@app.route("/schedule", methods=["POST"])
def schedule_endpoint() -> tuple[dict, int]:
    form = request.json
    try:
        url, options, savedir, namefield, auth_profile, module = parse_request(form)
    except ParameterError as e:
        print("Error: Invalid scheduled request:", e.message)
        return jsonify({"message": e.message}), 400

    try:
        add_request(url, options, savedir, namefield, auth_profile, module)
    except Exception:
        return jsonify({"message": "Internal server error."}), 500

    return jsonify({"message": "Request scheduled."}), 200


@app.route("/schedule", methods=["GET"])
def get_scheduled_requests() -> tuple[dict, int]:
    key = REQUESTS_PREFIX_BASE

    if redis_client is None:
        return jsonify({"message": "Redis not available."}), 500

    try:
        entries = redis_client.lrange(key, 0, -1)
    except Exception as e:
        print("ERROR: failed to read scheduled requests:", e)
        return jsonify({"message": "Internal server error."}), 500

    results: list[dict] = []
    for entry in entries:
        try:
            req = json.loads(entry)
        except Exception:
            print("WARNING: failed to parse stored request; skipping", entry)
            continue

        # Exclude `options` and `module` from API response
        if isinstance(req, dict):
            req.pop("options", None)
            req.pop("module", None)
            results.append(req)

    return jsonify(results), 200


def accept_scheduled(limit: int | None) -> tuple[dict, int]:
    """予約を 1 件ずつ受け付けの記録へ移し、解析を待たずに応答する。"""
    ids: list[str] = []
    failed = 0
    try:
        while limit is None or len(ids) < limit:
            with REQUESTS_LOCK:
                entry = redis_client.lindex(REQUESTS_PREFIX_BASE, 0)
                if entry is None:
                    break
                # 予約の削除と記録を 1 回で行う。途中で止まっても、予約が失われない
                pipe = redis_client.pipeline(transaction=True)
                pipe.lpop(REQUESTS_PREFIX_BASE)
                try:
                    intake_id = intakes.add(pipe, json.loads(entry))
                except Exception as e:
                    print("WARNING: Failed to read scheduled request:", e)
                    pipe.reset()
                    pipe.lpop(REQUESTS_PREFIX_BASE)
                    pipe.rpush(FAILED_REQUESTS_KEY, entry)
                    pipe.execute()
                    failed += 1
                    continue
                pipe.execute()
            ids.append(intake_id)
            EXECUTOR.submit(run_intake, intake_id)
    except Exception as e:
        print("ERROR: failed accepting scheduled requests:", e)
        return jsonify({"message": "Internal server error."}), 500
    return jsonify({
        "message": "Accepted scheduled requests.", "count": str(len(ids)),
        "failed": str(failed), "ids": ids}), 202


@app.route("/download/scheduled", methods=["POST"])
def download_scheduled() -> tuple[dict, int]:
    key = REQUESTS_PREFIX_BASE
    processed = 0
    failed = 0

    if redis_client is None:
        return jsonify({"message": "Redis not available."}), 500

    # Read optional body: {"count": XX} or {"count": "all"}
    form = request.json or {}
    count_raw = form.get("count")
    process_all = False
    count_limit = 0

    if count_raw is None or (isinstance(count_raw, str) and count_raw == "all"):
        process_all = True
    else:
        try:
            count_limit = max(int(count_raw), 1)
        except Exception:
            return jsonify({"message": "Invalid count parameter."}), 400

    try:
        is_async = parse_async(form)
    except ParameterError as e:
        return jsonify({"message": e.message}), 400
    if is_async:
        return accept_scheduled(None if process_all else count_limit)

    try:
        while True:
            if not process_all and processed >= count_limit:
                break

            with REQUESTS_LOCK:
                entry = redis_client.lpop(key)
            if entry is None:
                break

            try:
                req = json.loads(entry)
                # 許可リストの導入前に保存された予約が残っていることがある
                check_url(req.get("url"))
                check_options(req.get("options") or [])
                if req.get("module") is not None:
                    site_modules.check(req["module"])
                msg, code = handle_download(
                    req.get("url"), req.get("options") or [], req.get("savedir"),
                    req.get("namefield"), req.get("auth_profile"), req.get("module"))
            except Exception as e:
                print("WARNING: Failed to process scheduled request:", e)
                msg, code = None, 500
            if code == 401:
                # ログイン待ち: 予約を先頭へ戻し、ログイン要求をそのまま返す
                redis_client.lpush(key, entry)
                return msg, code
            if code != 200:
                # 失敗した予約は失われないよう退避し、残りの予約の処理を続ける
                redis_client.rpush(FAILED_REQUESTS_KEY, entry)
                failed += 1
                continue

            processed += 1
    except Exception as e:
        print("ERROR: failed processing scheduled requests:", e)
        return jsonify({"message": "Internal server error."}), 500

    return jsonify({
        "message": "Processed scheduled requests.", "count": str(processed),
        "failed": str(failed)}), 200


@app.route("/auth/profiles", methods=["GET"])
def get_auth_profiles() -> tuple[dict, int]:
    # プロファイル名と状態のみ返す。cookie の中身は返さない
    return jsonify(cookies.list_profiles(redis_client)), 200


def login_for_retry(key: str) -> dict[str, str]:
    """ログイン無しで積まれてログインを求められたジョブに、後から保存したログインを割り当てる。

    割り当てないと、ログインしても cookie 無しのままになり、再び実行されない。
    """
    data = redis_client.hgetall(key) or {}
    if data.get("error_code") != "login_required" or data.get("auth_profile"):
        return {}
    profile = cookies.resolve_profile(data.get("url"))
    if profile and cookies.profile_state(redis_client, profile) == "valid":
        return {"auth_profile": profile}
    return {}


@app.route("/download/retry", methods=["POST"])
def retry_failed_jobs() -> tuple[dict, int]:
    # 本文は省略できる。読めない本文を「省略」とみなすと全件を戻してしまうため、400 にする
    form = request.get_json(force=True, silent=True) if request.get_data() else {}
    if not isinstance(form, dict):
        return jsonify({"message": "Invalid request."}), 400
    ids = form.get("ids")
    if "ids" in form and not (
            isinstance(ids, list) and all(isinstance(i, str) for i in ids)):
        return jsonify({"message": "ids must be a list of job ids."}), 400

    if redis_client is None:
        return jsonify({"message": "Redis not available."}), 500

    prefix = f"{JOBS_PREFIX_BASE}:failed:"
    reset_count = 0

    try:
        if ids is None:
            keys = redis_client.scan_iter(match=f"{prefix}*")
        else:
            # 無い id に HSET すると一瞬でも空の記録ができるため、先に有無を確かめる
            keys = [k for k in (prefix + i for i in dict.fromkeys(ids))
                    if redis_client.exists(k)]
        for key in keys:
            try:
                # 項目単位 (failed_count のみ) で更新する。hgetall → hset (全体書き戻し)
                # だと、その間に worker が同じキーを in_progress へ RENAME した場合に
                # 空の hash を作り直してしまう (積み残しだった競合の解消)。
                # HSET の戻り値 (新規作成したフィールド数) で、直前まで存在しなかった
                # キーに書いてしまったかを判定できる: そのケースは作った hash を消す。
                fields = {"failed_count": "0", **login_for_retry(key)}
                if redis_client.hset(key, mapping=fields) == len(fields):
                    redis_client.delete(key)
                    continue
                reset_count += 1
            except Exception as e:
                print("WARNING: failed to reset failed_count for key", key, e)
                continue
        # 完了の記録は、指定されたときだけ積み直す (省略は、失敗の再試行だけ)
        for job_id in dict.fromkeys(ids or []):
            if job_status.requeue_completed(redis_client, job_id):
                reset_count += 1
        if reset_count:
            notify("queued")
        # 解析に失敗した受け付けは、最初に送られた内容でもう一度解析する
        for intake_id in intakes.failed_ids(redis_client) if ids is None else dict.fromkeys(ids):
            if intakes.restart(redis_client, intake_id):
                EXECUTOR.submit(run_intake, intake_id)
                reset_count += 1
    except Exception as e:
        print("ERROR: failed scanning failed jobs:", e)
        return jsonify({"message": "Internal server error."}), 500

    return jsonify({
        "message": "Reset failed_count for failed jobs.", "count": reset_count}), 200


@app.route("/jobs", methods=["GET"])
def get_jobs() -> tuple[dict, int]:
    if redis_client is None:
        return jsonify({"message": "Redis not available."}), 500
    try:
        result = job_status.list_jobs(redis_client)
        for job in result["jobs"]:
            # 動画サイトの URL は返さず、小さくして保存したものの URL に変える
            job["thumbnail"] = THUMBNAILS.path(job["id"], job["thumbnail"])
        return jsonify(result), 200
    except Exception as e:
        print("ERROR: failed to list jobs:", e)
        return jsonify({"message": "Internal server error."}), 500


@app.route("/jobs", methods=["DELETE"])
def delete_completed_jobs() -> tuple[dict, int]:
    # 対象を必ず書かせる。id を付け忘れた呼び出しで、すべてが消えるのを防ぐ
    if request.args.get("status") != "completed":
        return jsonify({"message": "status must be completed."}), 400
    if redis_client is None:
        return jsonify({"message": "Redis not available."}), 500
    try:
        count = job_status.remove_completed(redis_client)
    except Exception as e:
        print("ERROR: failed to remove completed jobs:", e)
        return jsonify({"message": "Internal server error."}), 500
    return jsonify({"message": "Removed.", "count": count}), 200


@app.route("/jobs/<path:job_id>", methods=["DELETE"])
def delete_job(job_id: str) -> tuple[dict, int]:
    if redis_client is None:
        return jsonify({"message": "Redis not available."}), 500
    try:
        removed = job_status.remove(redis_client, job_id)
    except Exception as e:
        print("ERROR: failed to remove job:", job_id, e)
        return jsonify({"message": "Internal server error."}), 500
    if removed is None:
        return jsonify({"message": "No such job."}), 404
    if not removed:
        return jsonify({"message": "The job is not finished."}), 409
    return jsonify({"message": "Removed."}), 200


@app.route("/jobs/thumbnails/<name>", methods=["GET"])
def get_thumbnail(name: str) -> Response:
    # 名前は 1 枚ごとに違うので、ブラウザに持たせておける
    response = send_from_directory(THUMBNAILS.directory, name, max_age=7 * 24 * 3600)
    response.cache_control.public = False
    response.cache_control.private = True
    return response


# ---- 通知 ----

@app.route("/push/key", methods=["GET"])
def get_push_key() -> tuple[dict, int]:
    return jsonify({"key": push.encode(push.public_bytes(push.private_key()))}), 200


@app.route("/push/history", methods=["GET"])
def get_push_history() -> tuple[dict, int]:
    if redis_client is None:
        return jsonify({"message": "Redis not available."}), 500
    return jsonify({"items": push_events.history(redis_client)}), 200


@app.route("/push/relogin-settings", methods=["GET"])
def get_relogin_settings() -> tuple[dict, int]:
    """サイトごとのセッション更新の通知設定。追加したサイトも含む。"""
    sites = [s for s in site_settings.list_all(redis_client)["sites"] if s["name"] != "*"]
    return jsonify({"sites": relogin.list_settings(sites)}), 200


@app.route("/push/relogin-settings/<name>", methods=["PUT"])
def put_relogin_setting(name: str) -> tuple[dict, int]:
    try:
        setting = relogin.save_setting(name, request.get_json(silent=True))
    except ValueError as e:
        raise ParameterError(str(e)) from None
    return jsonify(setting), 200


@app.route("/push/subscriptions", methods=["POST", "DELETE"])
def change_push_subscription() -> tuple[dict, int]:
    if redis_client is None:
        return jsonify({"message": "Redis not available."}), 500
    form = request.get_json(silent=True)
    try:
        if request.method == "POST":
            push.subscribe(redis_client, form)
            return jsonify({"message": "Subscribed."}), 201
        push.unsubscribe(redis_client, form.get("endpoint") if isinstance(form, dict) else None)
    except push.SubscriptionError as e:
        raise ParameterError(str(e)) from None
    return jsonify({"message": "Removed."}), 200


# ---- 通知を受け取る手順のページ (setup.html) ----

# Windows 版は、起動時に差し替える (版の種類と PC の値、配る証明書のファイル)
setup_info = lambda: {"platform": "docker"}  # noqa: E731
ca_certificate = lambda: None  # noqa: E731


@app.route("/setup/info", methods=["GET"])
def get_setup_info() -> tuple[dict, int]:
    return jsonify(setup_info()), 200


@app.route("/setup/ca.crt", methods=["GET"])
def get_ca_certificate() -> Response | tuple[dict, int]:
    path = ca_certificate()
    if path is None or not path.is_file():
        return jsonify({"message": "Not found."}), 404
    return Response(path.read_bytes(), mimetype="application/x-x509-ca-cert")


# ---- サイトの設定 (画面が読んで /download に入れる。直接の呼び出しには適用しない) ----

@app.route("/settings", methods=["GET"])
def get_settings() -> tuple[dict, int]:
    return jsonify(site_settings.list_all(redis_client)), 200


@app.route("/settings/default", methods=["PUT"])
def put_default_setting() -> tuple[dict, int]:
    site_settings.save_default(parse_setting(request.get_json(silent=True)))
    return jsonify({"message": "Saved."}), 200


@app.route("/settings/sites/<name>", methods=["PUT"])
def put_site_setting(name: str) -> tuple[dict, int]:
    form = request.get_json(silent=True)
    setting = parse_setting(form)
    try:
        cookies.validate_profile(name)
        setting["domains"] = site_settings.parse_domains(form.get("domains"))
    except ValueError as e:
        raise ParameterError(str(e)) from None
    site_settings.save_site(name, setting)
    return jsonify({"message": "Saved."}), 200


@app.route("/settings/sites/<name>", methods=["DELETE"])
def delete_site_setting(name: str) -> tuple[dict, int]:
    try:
        site_settings.remove_site(name)
    except ValueError as e:
        raise ParameterError(str(e)) from None
    except KeyError:
        return jsonify({"message": "No such site setting."}), 404
    return jsonify({"message": "Removed."}), 200


@app.errorhandler(OSError)
@app.errorhandler(json.JSONDecodeError)
def handle_settings_file_error(e: Exception) -> tuple[dict, int]:
    print("ERROR: failed to read or write settings:", e)
    return jsonify({"message": "設定のファイル (settings/sites.json) を読み書きできません。"}), 500


@app.errorhandler(ParameterError)
def handle_parameter_error(e: ParameterError) -> tuple[dict, int]:
    return jsonify({"message": e.message}), 400
