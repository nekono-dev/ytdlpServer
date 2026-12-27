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
import segno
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


def draw_qr(canvas: tk.Canvas, url: str, side: int, margin: int) -> None:
    """side の大きさの中に、周りに margin を残して、url の QR コードを描く。"""
    rows = segno.make(url, error="m", micro=False).matrix
    dot = (side - margin * 2) / len(rows)
    for y, row in enumerate(rows):
        for x, dark in enumerate(row):
            if dark:
                canvas.create_rectangle(margin + round(x * dot), margin + round(y * dot), margin + round((x + 1) * dot),
                                        margin + round((y + 1) * dot), fill="#000000", width=0)


class _Window:
    def __init__(self, root: tk.Tk, title: str) -> None:
        self.root = root
        self.scale = root.winfo_fpixels("1i") / 96
        base.styles(root, self.scale)
        root.title(title)
        root.resizable(width=False, height=False)

    def px(self, size: int) -> int:
        return round(size * self.scale)

    def body(self, height: int) -> tk.Frame:
        """帯より上の白い部分。中身は、確認済みの画像と同じ位置に at で置く。"""
        body = tk.Frame(self.root, background=base.WHITE, width=self.px(WIDTH), height=self.px(height))
        body.pack(fill="both", expand=True)
        return body

    def at(self, parent: tk.Misc, text: str, x: int, y: int, size: int = 13, *, bold: bool = False,
           color: str = "#1b1b1b", **options: object) -> tk.Label:
        """1 行の文を、左の端が x、上下の中心が y の位置に置く。"""
        font = (FAMILY, -self.px(size), "bold") if bold else (FAMILY, -self.px(size))
        label = tk.Label(parent, text=text, font=font, foreground=color, background=options.pop("background", base.WHITE),
                         anchor="w", borderwidth=0, padx=0, pady=0, **options)
        label.place(x=self.px(x), y=self.px(y), anchor="w")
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
        body = self.body(331)
        picture = Image.open(PICTURE).resize((self.px(232), self.px(228)), Image.LANCZOS)
        png = io.BytesIO()
        picture.save(png, "PNG")
        self.picture = tk.PhotoImage(master=root, data=base64.b64encode(png.getvalue()))
        tk.Label(body, image=self.picture, background=base.WHITE, borderwidth=0).place(
            x=self.px(20), rely=1, anchor="sw")
        self.at(body, "スマートフォンで通知を受け取りますか？", 272, 36, 18, bold=True)
        self.at(body, "スマホの通知機能が必要な場合は、SSL（通信の暗号化）を有", 272, 68)
        self.at(body, "効にしてください。", 272, 90)
        self.at(body, "SSL を有効にする場合", 272, 119, bold=True)
        for y, line in ((145, "この PC とスマホの両方で設定が必要です"), (169, "この PC の IP アドレスを固定します"),
                        (193, "スマホに、この PC が作った証明書を信頼させます"), (218, "設定には時間がかかります")):
            self.at(body, "•", 278, y)
            self.at(body, line, 290, y)
        self.at(body, "かんたんに始めたい場合", 272, 249, bold=True)
        self.at(body, "SSL なしで続けられます。通知のほかは同じように使え、後か", 272, 271)
        self.at(body, "ら設定画面で有効にできます。", 272, 292)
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
        body = self.body(377)
        self.at(body, "スマートフォンに証明書を入れます", 26, 35, 18, bold=True)
        self.at(body, "スマホを同じ LAN（Wi-Fi）につなぎ、カメラで QR コードを読み取ってください。", 26, 66)
        tk.Frame(body, background="#dddddd").place(x=self.px(26), y=self.px(89), width=self.px(WIDTH - 52), height=1)
        self.qr = tk.Canvas(body, width=self.px(196), height=self.px(196), background=base.WHITE, highlightthickness=0)
        self.qr.place(x=self.px(26), y=self.px(108))
        draw_qr(self.qr, url, self.px(196), margin=self.px(12))
        self.at(body, "開くページ", 248, 119, bold=True)
        self.link = self.at(body, url, 248, 140, color=base.BLUE, cursor="hand2", takefocus=True)
        self.link.configure(font=(FAMILY, -self.px(13), "underline"))
        for event in ("<Button-1>", "<Return>"):
            self.link.bind(event, lambda _: open_link(url))
        self.at(body, "ページの案内に沿って行うこと", 248, 174, bold=True)
        for y, line in ((203, "1. PC のアドレスを固定する（事前準備）"), (228, "2. 証明書を入れて、信頼する"),
                        (254, "3. ホーム画面に追加して、通知を有効にする")):
            self.at(body, line, 256, y)
        box = tk.Frame(body, background="#f3f3f3")
        box.place(x=self.px(26), y=self.px(318), width=self.px(WIDTH - 52), height=self.px(37))
        self.status = self.at(box, WAITING, 11, 18, color="#444444", background="#f3f3f3")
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
