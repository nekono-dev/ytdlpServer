"""通知領域のアイコンとメニュー。Windows だけで動く (テストでは pystray の偽の表示を使う)。"""
from __future__ import annotations

import time
from typing import TYPE_CHECKING

import pystray
from PIL import Image, ImageDraw

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

NAME = "ytdlp Server"
TITLE_MAX, MESSAGE_MAX = 127, 255   # Windows が受け取れる長さ
WM_QUERYENDSESSION, WM_ENDSESSION = 0x0011, 0x0016


def _image(path: Path, *, error: bool) -> Image.Image:
    image = Image.open(path).convert("RGBA").resize((64, 64))
    if error:
        draw = ImageDraw.Draw(image)
        draw.ellipse((28, 28, 63, 63), fill="#d32f2f", outline="white", width=3)
        draw.line((45, 36, 45, 48), fill="white", width=5)
        draw.line((45, 52, 45, 56), fill="white", width=5)
    return image


class Tray:
    def __init__(self, icon: Path, app: object) -> None:
        """app は、メニューから呼ぶ操作を持つもの (ytdlp_server.App)。"""
        self.images = {error: _image(icon, error=error) for error in (False, True)}
        item = pystray.MenuItem

        def call(action: Callable[[], None]) -> Callable[[], None]:
            return lambda: action()

        self.icon = pystray.Icon("ytdlpServer", self.images[False], f"{NAME} (起動しています)", pystray.Menu(
            item("画面を開く", call(app.open_page), default=True, enabled=lambda _: app.running),
            item("設定ファイルを開く", call(app.open_config)),
            item("保存先を開く", call(app.open_downloads), enabled=lambda _: app.running),
            item("ログを開く", call(app.open_log)),
            pystray.Menu.SEPARATOR,
            item("サインイン時に起動", call(app.toggle_autostart), checked=lambda _: app.autostart_enabled,
                 enabled=lambda _: app.autostart is not None),
            pystray.Menu.SEPARATOR,
            item("再起動", call(app.restart)),
            item("終了", call(app.quit))))
        handlers = getattr(self.icon, "_message_handlers", None)
        if handlers is not None:
            # pystray は知らない知らせに 0 を返す。そのままだと、サインアウトや PC の再起動を断ることになる
            handlers[WM_QUERYENDSESSION] = lambda _w, _l: 1
            handlers[WM_ENDSESSION] = lambda w, _l: app.session_ended() if w else 0

    def run(self, setup: Callable[[], None]) -> None:
        """アイコンを出し、stop() まで戻らない。メインのスレッドで呼ぶ。setup は別のスレッドで呼ばれる。"""
        def ready(icon: pystray.Icon) -> None:
            # サインインの直後は、通知領域の準備ができていないことがある
            for _ in range(60):
                try:
                    icon.visible = True
                    break
                except OSError as e:
                    print("WARNING: could not show the icon:", e)
                    time.sleep(1)
            setup()
        self.icon.run(ready)

    def stop(self) -> None:
        self.icon.stop()

    def show(self, status: str, *, error: bool = False) -> None:
        """アイコンの見た目と、マウスを乗せたときの文を変える。"""
        self._try(setattr, self.icon, "icon", self.images[error])
        self._try(setattr, self.icon, "title", f"{NAME} - {status}"[:TITLE_MAX])
        self._try(self.icon.update_menu)

    def notify(self, message: str, title: str = NAME) -> None:
        self._try(self.icon.notify, message[:MESSAGE_MAX], title[:63])

    @staticmethod
    def _try(action: Callable, *args: object) -> None:
        try:
            action(*args)
        except Exception as e:  # noqa: BLE001 (表示を変えられなくても、起動や終了は続ける)
            print("WARNING: could not update the icon:", repr(e))
