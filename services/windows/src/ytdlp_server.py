"""Windows 版の起動。通知領域に常駐し、設定が正しければサーバを始める。

--quit・--restart は、動いているアプリを終わらせる・起動し直す (自動テストや、入れ替えの手順に使う)。
--settings は、設定画面だけを開く。画面の部品 (Tk) を通知領域のものと混ぜないよう、別のプロセスにする。
"""
from __future__ import annotations

import contextlib
import os
import socket
import subprocess
import sys
import threading
import traceback
from pathlib import Path

import app_config
import update_check
import winget
from autostart import Autostart
from gateway import is_lan
from log_file import LogFile
from single_instance import SIGNALS, SingleInstance
from tray import Tray
from winjob import child_environment

RESTARTED = "--restarted"
SETTINGS = "--settings"
ACCEPTED = "missing-accepted"   # 無いまま使うと利用者が決めたもの
UPDATE_DELAY = float(os.environ.get("YTDLP_UPDATE_DELAY") or update_check.FIRST_DELAY)   # 自動テストで短くする
RESTART_WAIT = 40   # 前のプロセスが、ダウンロードなどを止めて終わるまで
FROZEN = getattr(sys, "frozen", False)
COMMAND = [sys.executable] if FROZEN else [sys.executable, str(Path(__file__).resolve())]
PORT_FILE = "port"   # 動いている間だけある。2 つ目の起動が、開くポートを知るため


def data_dir() -> Path:
    return Path(os.environ.get("YTDLP_DATA_DIR") or Path(os.environ["LOCALAPPDATA"]) / "ytdlpServer")


def app_dir() -> Path:
    """設定ファイルと既定の保存先を置く場所。exe のあるフォルダ。

    exe にせずに動かすときは、リポジトリに書き込まないよう、データの置き場を使う。
    """
    if folder := os.environ.get("YTDLP_APP_DIR"):   # 自動テストで、配布するフォルダに書き込まないため
        return Path(folder)
    return Path(sys.executable).parent if FROZEN else data_dir()


def open_target(target: str) -> None:
    """ページやフォルダを、利用者の既定のアプリで開く。"""
    print("INFO: open:", target)
    if os.environ.get("YTDLP_NO_OPEN"):   # 自動テストで、窓を開かずに確かめるため
        return
    try:
        os.startfile(target)
    except OSError as e:
        print("ERROR: could not open:", target, e)


def open_settings(port_problem: str = "") -> None:
    """設定画面を開く。port_problem は、ポート番号の欄に示す理由。"""
    print("INFO: open settings", port_problem)
    if os.environ.get("YTDLP_NO_OPEN"):
        return
    subprocess.Popen([*COMMAND, SETTINGS, port_problem], env=child_environment())  # noqa: S603


def settings_instance(data: Path) -> SingleInstance:
    return SingleInstance(data / "settings-window")


def read_accepted(data: Path) -> set[str]:
    try:
        return set((data / ACCEPTED).read_text(encoding="utf-8").split())
    except OSError:
        return set()


def write_accepted(data: Path, names: set[str]) -> None:
    (data / ACCEPTED).write_text("\n".join(sorted(names)), encoding="utf-8")


def run_settings(data: Path, port_problem: str) -> None:
    """設定画面を出し、閉じるまで戻らない。"""
    import settings_window  # noqa: PLC0415 (常駐する側では、画面の部品を読み込まない)
    instance = settings_instance(data)
    if not instance.acquire():
        settings_window.show_existing()
        return

    def wait_quit() -> None:   # アプリを終わらせたら閉じる。開いたままだと、exe を入れ替えられない
        instance.wait_signal()
        with winget.UPDATING:
            os._exit(0)

    def saved(missing: set[str]) -> None:
        write_accepted(data, missing)
        if not SingleInstance(data).send("restart"):
            subprocess.Popen(COMMAND, env=child_environment())  # noqa: S603
    threading.Thread(target=wait_quit, daemon=True).start()
    settings_window.run(app_dir() / app_config.FILE_NAME, saved=saved, open_link=open_target,
                        port_problem=port_problem, latest=update_check.read_latest(data),
                        version=update_check.app_version(), address=lambda: running_url(data))
    with winget.UPDATING:   # 画面を閉じても、始めた入れ替えは終わらせる
        pass


def lan_address() -> str:
    """LAN の端末から見た、この PC の IP アドレス。無ければ空文字。"""
    found = []
    # 外へ向かうときに使うアドレスを先に見る。仮想マシン用などのアドレスは、スマートフォンから開けない
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))   # UDP なので、何も送られない
        found.append(s.getsockname()[0])
    with contextlib.suppress(OSError):
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    return next((a for a in found if is_lan(a) and not a.startswith(("127.", "169.254."))), "")


def lan_url(port: int) -> str:
    """スマートフォンで開くアドレス。分からなければ、この PC で開くアドレス。"""
    return f"http://{lan_address() or '127.0.0.1'}:{port}/"


def running_url(data: Path) -> str | None:
    """動いているサーバを LAN から開くアドレス。LAN につながっていなければ空文字、動いていなければ None。"""
    try:
        port = int((data / PORT_FILE).read_text(encoding="utf-8"))
        socket.create_connection(("127.0.0.1", port), timeout=1).close()   # 異常終了で残ったファイルを信じない
    except (OSError, ValueError):
        return None
    return lan_url(port) if lan_address() else ""


class App:
    def __init__(self, data: Path, instance: SingleInstance, *, restarted: bool) -> None:
        self.data, self.instance, self.restarted = data, instance, restarted
        self.config_file = app_dir() / app_config.FILE_NAME
        self.port_file = data / PORT_FILE
        self.config: app_config.Config | None = None
        self.server = None
        self.autostart = Autostart(subprocess.list2cmdline(COMMAND), data) if FROZEN else None
        self._lock = threading.Lock()
        self._ending = False
        icons = Path(getattr(sys, "_MEIPASS", "")) / "web" if FROZEN else Path(__file__).parents[2] / "web/src"
        self.tray = Tray(icons / "icons/icon-192.png", self)

    # ---- 起動と終了 --------------------------------------------------------
    def run(self) -> None:
        threading.Thread(target=self._wait_signals, daemon=True).start()
        self.tray.run(self._start)

    def _start(self) -> None:
        with self._lock:
            if self._ending:
                return
            try:
                self.port_file.unlink(missing_ok=True)
                created = app_config.create_template(self.config_file)
                try:
                    config = app_config.load(self.config_file)
                except app_config.ConfigError as e:
                    self._failed("設定が必要です" if created else "設定に誤りがあります", str(e))
                    open_settings()
                    return
                from server import Server  # noqa: PLC0415 (設定を確かめるまで、共用のモジュールを読み込まない)
                server = Server(config, self.config_file, self.data, port_wait=10 if self.restarted else 0)
                server.start()
            except app_config.ConfigError as e:   # ポートが使用中か、フォルダに書き込めない
                self._failed("設定に誤りがあります", str(e))
                if str(e).startswith("port: "):
                    open_settings(str(e).removeprefix("port: "))
                return
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                self._failed("起動できませんでした", f"{e}\n詳しくは、メニューの「ログを開く」を見てください。")
                return
            self.config, self.server = config, server
            self.port_file.write_text(str(config.port), encoding="utf-8")
        self._started()

    def _started(self) -> None:
        url = lan_url(self.config.port)
        self._show_running(url)
        first = False
        if self.autostart:
            try:
                first = self.autostart.prepare()
            except OSError as e:
                print("WARNING: could not register autostart:", e)
            self._show_running(url)
        if first:
            self.tray.notify(f"動き始めました。スマートフォンでは {url} を開いてください。"
                             "次からは、サインインすると自動で動きます。")
        missing, accepted = set(self.config.missing), read_accepted(self.data)
        if missing - accepted:
            open_settings()
        if accepted - missing:   # 用意されたものがまた無くなったら、改めて知らせる
            write_accepted(self.data, accepted & missing)
        if self.config.check_updates or self.config.auto_update:
            checker = update_check.Checker(self.data, self._tools, self.tray.notify,
                                           tell=self.config.check_updates, auto=self.config.auto_update)
            threading.Thread(target=checker.run, args=(UPDATE_DELAY,), daemon=True).start()

    def _tools(self) -> dict[str, str]:
        """今の exe の場所。設定画面での入れ替えで変わることがある。"""
        return app_config.find_tools(app_config.read_for_edit(self.config_file), self.config_file.parent)

    def _show_running(self, url: str) -> None:
        missing = "、".join(self.config.missing)
        self.tray.show(f"{url} ({missing} が見つかりません)" if missing else url, error=bool(missing))

    def _failed(self, title: str, reason: str) -> None:
        print(f"ERROR: {title}:", reason.replace("\n", " / "))
        self.tray.show(f"{title}: {reason}", error=True)
        self.tray.notify(reason, title)

    def _wait_signals(self) -> None:
        while True:
            {"quit": self.quit, "restart": self.restart}[self.instance.wait_signal()]()

    def _end(self, *, restart: bool) -> None:
        with self._lock:   # 起動の途中なら、終わるのを待つ
            if self._ending:
                return
            self._ending = True
            self.tray.show("終了しています")
            try:
                self.port_file.unlink(missing_ok=True)
                if self.server:
                    self.server.stop()
                with winget.UPDATING:   # 自動更新の途中なら、終わらせる
                    pass
            except Exception:  # noqa: BLE001 (止めきれなくても、プロセスの終了で一緒に止まる)
                traceback.print_exc()
            if not restart:
                settings_instance(self.data).send("quit")
            if restart:   # 新しいプロセスは、このプロセスが終わるのを待ってから始まる
                subprocess.Popen([*COMMAND, RESTARTED], env=child_environment())  # noqa: S603
        self.tray.stop()

    def quit(self) -> None:
        threading.Thread(target=self._end, kwargs={"restart": False}).start()

    def restart(self) -> None:
        threading.Thread(target=self._end, kwargs={"restart": True}).start()

    def session_ended(self) -> int:
        """サインアウトか PC の終了。この後すぐにプロセスが止められるため、待たずに終わる。

        記録は途中で切れても壊れず、途切れたダウンロードは次の起動で続きから行う。
        """
        print("INFO: the session is ending")
        self.port_file.unlink(missing_ok=True)
        os._exit(0)

    # ---- メニューの操作 ----------------------------------------------------
    @property
    def running(self) -> bool:
        return self.server is not None and not self._ending

    @property
    def autostart_enabled(self) -> bool:
        return self.autostart is not None and self.autostart.enabled()

    def toggle_autostart(self) -> None:
        try:
            if self.autostart.enabled():
                self.autostart.disable()
            else:
                self.autostart.enable()
            self.autostart.mark.touch()   # 選んだ後は、起動のたびに有効へ戻さない
        except OSError as e:
            print("ERROR: could not change autostart:", e)
            self.tray.notify(f"自動起動を変更できませんでした: {e}")

    def open_page(self) -> None:
        if self.config:
            open_target(f"http://127.0.0.1:{self.config.port}/")

    @staticmethod
    def open_settings() -> None:
        open_settings()

    def open_downloads(self) -> None:
        if self.config:
            open_target(self.config.download_dir)

    def open_log(self) -> None:
        open_target(str(self.data / "logs"))


def open_running(data: Path) -> None:
    """2 つ目の起動。動いているアプリの画面を開く。設定の誤りで止まっているなら、設定画面を開く。"""
    try:
        port = int((data / PORT_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        open_settings()
    else:
        open_target(f"http://127.0.0.1:{port}/")


def main(args: list[str]) -> int:
    data = data_dir()
    data.mkdir(parents=True, exist_ok=True)
    instance = SingleInstance(data)
    for signal in SIGNALS:
        if f"--{signal}" in args:
            return 0 if instance.send(signal) else 1
    restarted = RESTARTED in args
    log = LogFile(data / "logs")
    sys.stdout = sys.stderr = log
    if SETTINGS in args:
        run_settings(data, "".join(args[args.index(SETTINGS) + 1:]))
        return 0
    if not instance.acquire(RESTART_WAIT if restarted else 0):
        open_running(data)
        return 0
    print("INFO: ---- ytdlp Server", update_check.app_version() or "(no version)", " ".join(COMMAND))
    App(data, instance, restarted=restarted).run()
    print("INFO: ---- ended")
    return 0


if __name__ == "__main__":
    code = main(sys.argv[1:])
    # 解析を待っているスレッドが残っていても終わる。残った yt-dlp は、組のハンドルが閉じて一緒に止まる
    os._exit(code)
