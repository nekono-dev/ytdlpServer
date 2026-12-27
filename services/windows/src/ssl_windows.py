"""SSL の画面 (Tk)。初回起動で使うかを選ぶダイアログと、スマートフォンに証明書を入れるための画面。

寸法と文は、確認済みの画像 (初回のダイアログは案 A) に合わせる。大きさは画面の拡大率を掛ける。
"""
from __future__ import annotations

import base64
import io
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import TYPE_CHECKING

import app_config
import settings_window as base
from PIL import Image

if TYPE_CHECKING:
    from collections.abc import Callable

WELCOME_TITLE = "ytdlp Server へようこそ"
CERTIFICATE_TITLE = "ytdlp Server の設定 - SSL"
# 通知が届いた絵 (2 倍の大きさ)。exe では、展開先 (_MEIPASS) に置かれる
PICTURE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "welcome.png"
FAMILY, BAND, WIDTH = "Yu Gothic UI", "#f0f0f0", 660
WAITING = "スマホからの SSL の接続を待っています…　つながると、ここに表示します。"
CONNECTED = "スマホから SSL でつながりました。"
CONNECTED_POLL = 1000   # つながったかを見る間隔 (ミリ秒)


class _Window:
    def __init__(self, root: tk.Tk, title: str) -> None:
        self.root = root
        self.scale = root.winfo_fpixels("1i") / 96
        base.styles(root, self.scale)
        root.title(title)
        root.resizable(width=False, height=False)

    def px(self, size: int) -> int:
        return round(size * self.scale)

    def label(self, parent: tk.Misc, text: str, size: int = 13, *, bold: bool = False, color: str = "#1b1b1b",
              top: int = 0, **options: object) -> tk.Label:
        font = (FAMILY, -self.px(size), "bold") if bold else (FAMILY, -self.px(size))
        label = tk.Label(parent, text=text, font=font, foreground=color, background=options.pop("background", base.WHITE),
                         justify="left", anchor="w", borderwidth=0, padx=0, pady=0, **options)
        label.pack(anchor="w", pady=(self.px(top), 0))
        return label

    def band(self, buttons: list[tuple[str, int, Callable[[], None]]]) -> list[ttk.Button]:
        """下の灰色の帯。ボタンを右に寄せて並べる。buttons は、文、幅、押したときの処理。"""
        band = tk.Frame(self.root, background=BAND)
        band.pack(side="bottom", fill="x")
        line = tk.Frame(band, background=BAND)
        line.pack(side="right", padx=self.px(20), pady=self.px(13))
        found = []
        for column, (text, width, command) in enumerate(buttons):
            line.columnconfigure(column, minsize=self.px(width + (10 if column else 0)))
            button = ttk.Button(line, text=text, command=command)
            button.grid(row=0, column=column, sticky="nsew", padx=(self.px(10) if column else 0, 0), ipady=self.px(4))
            found.append(button)
        return found


class Welcome(_Window):
    """初回のダイアログ。2 つの選択肢を同じ見た目で並べ、どちらも初めから選ばない。閉じると SSL なし。"""

    def __init__(self, root: tk.Tk, file: Path) -> None:
        super().__init__(root, WELCOME_TITLE)
        self.file = file
        self.problem = ""
        self.buttons = self.band([("SSL を有効にする", 180, self.enable), ("SSL なしで続ける", 180, root.destroy)])
        body = tk.Frame(root, background=base.WHITE, width=self.px(WIDTH))
        body.pack(fill="both", expand=True)
        picture = Image.open(PICTURE).resize((self.px(232), self.px(228)), Image.LANCZOS)
        png = io.BytesIO()
        picture.save(png, "PNG")
        self.picture = tk.PhotoImage(master=root, data=base64.b64encode(png.getvalue()))
        tk.Label(body, image=self.picture, background=base.WHITE, borderwidth=0).pack(
            side="left", anchor="s", padx=(self.px(20), self.px(20)))
        text = tk.Frame(body, background=base.WHITE, width=self.px(368))
        text.pack(side="left", fill="y", padx=(0, self.px(20)), pady=(self.px(24), self.px(20)))
        self.label(text, "スマートフォンで通知を受け取りますか？", 18, bold=True)
        self.label(text, "スマホの通知機能が必要な場合は、SSL（通信の暗号化）を有\n効にしてください。", top=10)
        self.label(text, "SSL を有効にする場合", bold=True, top=8)
        for line in ("この PC とスマホの両方で設定が必要です", "この PC の IP アドレスを固定します",
                     "スマホに、この PC が作った証明書を信頼させます", "設定には時間がかかります"):
            self.label(text, f"  •  {line}", top=4)
        self.label(text, "かんたんに始めたい場合", bold=True, top=12)
        self.label(text, "SSL なしで続けられます。通知のほかは同じように使え、後か\nら設定画面で有効にできます。")
        root.bind("<Escape>", lambda _: root.destroy())

    def enable(self) -> None:
        try:
            app_config.save(self.file, {**app_config.read_for_edit(self.file), "ssl": True})
        except app_config.ConfigError as e:
            self.problem = str(e)
            print("ERROR: could not enable SSL:", e)
        self.root.destroy()


class Certificate(_Window):
    """スマートフォンに証明書を入れるための画面。"""

    def __init__(self, root: tk.Tk, url: str, connected: Path, *, stop: Callable[[], None],
                 open_link: Callable[[str], None]) -> None:
        """url は setup.html を開くアドレス。connected は、ほかの端末が SSL でつながると更新されるファイル。"""
        super().__init__(root, CERTIFICATE_TITLE)
        self.connected, self.stop_ssl, self.since = connected, stop, time.time()
        self.buttons = self.band([("SSL の設定をやめる", 180, self.stop), ("閉じる", 100, root.destroy)])
        body = tk.Frame(root, background=base.WHITE)
        body.pack(fill="both", expand=True)
        page = tk.Frame(body, background=base.WHITE)
        page.pack(padx=self.px(26), pady=self.px(22), fill="x")
        self.label(page, "スマートフォンに証明書を入れます", 18, bold=True)
        self.label(page, "スマホを同じ LAN（Wi-Fi）につなぎ、カメラで QR コードを読み取ってください。", top=10)
        tk.Frame(page, background="#dddddd", height=1, width=self.px(WIDTH - 52)).pack(fill="x", pady=(self.px(14), self.px(18)))
        row = tk.Frame(page, background=base.WHITE)
        row.pack(fill="x")
        self.qr = tk.Canvas(row, width=self.px(196), height=self.px(196), background=base.WHITE, highlightthickness=0)
        self.qr.pack(side="left")
        base.draw_qr(self.qr, url, self.px(196))
        text = tk.Frame(row, background=base.WHITE)
        text.pack(side="left", anchor="n", padx=(self.px(26), 0))
        self.label(text, "開くページ", bold=True)
        self.link = self.label(text, url, color=base.BLUE, cursor="hand2", takefocus=True)
        self.link.configure(font=(FAMILY, -self.px(13), "underline"))
        for event in ("<Button-1>", "<Return>"):
            self.link.bind(event, lambda _: open_link(url))
        self.label(text, "ページの案内に沿って行うこと", bold=True, top=12)
        for line in ("1. PC のアドレスを固定する（事前準備）", "2. 証明書を入れて、信頼する",
                     "3. ホーム画面に追加して、通知を有効にする"):
            self.label(text, f"  {line}", top=6)
        self.status = self.label(page, WAITING, color="#444444", background="#f3f3f3", top=14)
        self.status.configure(padx=self.px(11), pady=self.px(8))
        self.status.pack_configure(fill="x")
        root.bind("<Escape>", lambda _: root.destroy())
        self.polling = root.after(CONNECTED_POLL, self.poll)
        self.status.bind("<Destroy>", lambda _: root.after_cancel(self.polling))

    def poll(self) -> None:
        try:
            if self.connected.stat().st_mtime >= self.since:
                self.status["text"] = CONNECTED
        except OSError:
            pass   # まだつながっていない
        self.polling = self.root.after(CONNECTED_POLL, self.poll)

    def stop(self) -> None:
        self.stop_ssl()
        self.root.destroy()
