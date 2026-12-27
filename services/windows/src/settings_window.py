"""設定画面 (Tk)。設定ファイルを読み書きし、保存したら呼び出し元へ知らせる。

画面の部品とファイルの選択には、Windows 標準のものが使われる。
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, ttk
from typing import TYPE_CHECKING

import app_config
import segno
import update_check
import winget

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

TITLE = "ytdlp Server の設定"
WHITE, GREY, RED, GREEN, AMBER, BLUE = "#ffffff", "#5a5a5a", "#b3261e", "#0f6b2f", "#8a4b00", "#0b5cad"
IN_USE = "ダウンロード中は、入れ替えができません"
HOW = ("「winget でインストール」で、まとめて入れられます。",
       "\nこの PC では winget を使えないため、「詳細設定」で場所を指定してください。")
TERMS = "続けると、winget と各ソフトウェアの利用条件に同意したことになります。"


@dataclass(frozen=True)
class Tool:
    key: str
    name: str
    role: str


TOOLS = (
    Tool("yt_dlp", "yt-dlp", "動画の情報を調べ、取得する"),
    Tool("ffmpeg", "ffmpeg", "映像と音声を 1 つにまとめる"),
    Tool("deno", "deno", "YouTube の取得に使う"),
)
RELEASES = "https://github.com/nekono-dev/ytdlpServer/releases/latest"
MANUAL = "https://github.com/nekono-dev/ytdlpServer/blob/main/docs/manual/windows.md"   # 自分で入手する方法
MISSING, OWN, OLD, CURRENT = "missing", "own", "old", "current"   # 無い、winget 以外で入れた、winget 版で古い、winget 版


@dataclass(frozen=True)
class Action:
    """一覧の下のボタン。kinds に当てはまるものを、まとめて扱う。"""

    label: str
    kinds: tuple[str, ...]
    working: str
    done: str
    title: str = ""   # 確認の題名と、続けるボタン。空なら確認しない
    go: str = ""


INSTALL = Action("winget でインストール", (MISSING,), "入れています…", "インストールしました",
                 "winget でインストールしますか？", "インストール")
UPGRADE = Action("winget で更新", (OLD,), "更新しています…", "更新しました")
REPLACE = Action("winget版に変更", (OWN,), "入れています…", "winget版に変更しました", "winget版に変更しますか？", "変更")
REMOVE = Action("winget版をアンインストール", (OLD, CURRENT), "削除しています…", "アンインストールしました",
                "winget版をアンインストールしますか？", "アンインストール")
ACTIONS = (INSTALL, UPGRADE, REPLACE, REMOVE)
WIDTH = 620   # 欄の並ぶ部分の幅
ADDRESS_POLL = 2   # サーバが動いているかを見る間隔 (秒)
POLL = 200   # 別のスレッドの結果を受け取る間隔 (ミリ秒)
NUMBERS = (("port", "ポート番号"), ("ssl_port", "SSL のポート番号"), ("max_downloads", "同時にダウンロードする数"), ("retry_count", "失敗したときに試す回数"))


def styles(root: tk.Tk, scale: float) -> tuple:
    """ttk の部品の見た目を決める。使う書体を返す。"""

    def px(*sizes: int) -> object:
        found = tuple(round(s * scale) for s in sizes)
        return found if len(found) > 1 else found[0]
    style, font = ttk.Style(root), ("Yu Gothic UI", 9)
    style.configure(".", font=font)
    style.configure("TNotebook.Tab", font=(font[0], 10), padding=px(20, 7))
    style.configure("Page.TFrame", background=WHITE)
    style.configure("Page.TCheckbutton", background=WHITE)
    for name, options in {"Page": {}, "Name": {"font": (*font, "bold")}, "Sub": {"foreground": GREY},
                          "Link": {"foreground": BLUE, "font": (*font, "underline")}}.items():
        style.configure(f"{name}.TLabel", background=WHITE, **options)

    # Windows 標準のボタンは色を変えられないため、枠を別の見た目 (clam) から借りる。形をそろえるため、すべてのボタンに使う
    style.element_create("Fill.border", "from", "clam")
    for name, ink, color, edge, over, over_edge in (
            ("", "#1b1b1b", "#fdfdfd", "#b8b8b8", "#e5f1fb", BLUE),
            ("Primary.", WHITE, BLUE, BLUE, "#083f78", "#083f78"),
            ("Danger.", WHITE, RED, RED, "#8c1d18", "#8c1d18")):
        button, on = f"{name}TButton", ("pressed", "active", "focus")
        style.layout(button, [("Fill.border", {"sticky": "nswe", "children": [
            ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])
        style.configure(button, background=color, foreground=ink, bordercolor=edge, lightcolor=color, darkcolor=color,
                        relief="raised", anchor="center", padding=px(9, 4), font=(*font, "bold") if name else font)
        fills = [("disabled", "#c8c8c8" if name else "#f3f3f3"), *((state, over) for state in on)]
        style.map(button, foreground=[("disabled", GREY if name else "#8a8a8a")],
                  bordercolor=[("disabled", "#c8c8c8"), *((state, over_edge) for state in on)],
                  **{part: fills for part in ("background", "lightcolor", "darkcolor")})
    return font


def draw_qr(canvas: tk.Canvas, url: str, side: int) -> None:
    """side の大きさの中に、url の QR コードを描く。周りに、点 4 つ分の余白を取る。"""
    rows = segno.make(url, error="m", micro=False).matrix
    dot = max(side // (len(rows) + 8), 1)
    start = (side - len(rows) * dot) // 2
    for y, row in enumerate(rows):
        for x, dark in enumerate(row):
            if dark:
                canvas.create_rectangle(start + x * dot, start + y * dot, start + (x + 1) * dot, start + (y + 1) * dot,
                                        fill="#000000", width=0)


class SettingsWindow:
    def __init__(self, root: tk.Tk, file: Path, *, saved: Callable[[set[str]], None],
                 open_link: Callable[[str], None], port_problem: str = "",
                 latest: dict[str, str] | None = None, version: str = "",
                 address: Callable[[], str | None] = lambda: None, ssl_problem: str = "",
                 open_certificate: Callable[[], None] = lambda: None) -> None:
        """saved は保存した後に呼ぶ。引数は、無いまま使うと決めた exe の名前。

        latest は、最後に確認した最新の版。version は、このアプリの版。
        address は、LAN から開くアドレスを返す。LAN が無ければ空文字、サーバが動いていなければ None。
        ssl_problem は、SSL を始められなかった理由。open_certificate は、証明書を入れる画面を開く。
        """
        self.root, self.file, self.saved, self.open_link = root, file, saved, open_link
        self.scale = root.winfo_fpixels("1i") / 96   # 画面の拡大率
        self.port_problem = port_problem
        self.ssl_problem, self.open_certificate = ssl_problem, open_certificate
        start = app_config.read_for_edit(file)
        self.ssl = tk.BooleanVar(root, start["ssl"] is True)
        self.ssl_saved = start["ssl"] is True   # 保存してある SSL の設定。動いているサーバが使っている
        hosts = start["allowed_hosts"]
        self.check = tk.BooleanVar(root, start["check_updates"] is not False)
        self.latest, self.version = dict(latest or {}), version
        if not self.check.get():
            self.latest.pop(update_check.APP, None)
        self.versions: dict[tuple[str, str], str | None] = {}   # 項目と場所ごとの、今の版。None は調べている間
        self.results: queue.Queue[Callable[[], None]] = queue.Queue()   # 別のスレッドから、画面のスレッドに頼むこと
        self.auto = tk.BooleanVar(root, start["auto_update"] is True)
        self.has_winget = bool(winget.executable())
        self.busy: dict[str, str] = {}   # winget で操作している間、項目ごとの進み具合
        self.used = False   # yt-dlp が動いているか
        self.kinds: dict[str, str] = {}   # 項目ごとの、入れ方
        self.buttons: dict[Action, ttk.Button] = {}
        self.running = app_config.find_tools(start, file.parent)["yt_dlp"]   # 常駐する側が使っている yt-dlp
        self.vars = {name: tk.StringVar(root, str(value)) for name, value in start.items()
                     if name not in ("allowed_hosts", "check_updates", "auto_update", "ssl")}
        self.notes: dict[str, ttk.Label] = {}   # 項目の横に出す、状態や誤り
        self.hints: dict[str, tk.Label] = {}
        self.font = styles(root, self.scale)
        root.title(TITLE)
        root.resizable(width=False, height=False)
        self.footer = ttk.Frame(root, padding=self.px(16, 12))
        self.footer.pack(side="bottom", fill="x")
        self.book = ttk.Notebook(root)
        self.book.pack(fill="both", expand=True, padx=self.px(16), pady=(self.px(12), 0))
        self.basic, self.advanced = (ttk.Frame(self.book, padding=self.px(16), style="Page.TFrame") for _ in range(2))
        self.book.add(self.basic, text="基本", padding=0)
        self.book.add(self.advanced, text="詳細設定", padding=0)
        for page in (self.basic, self.advanced):
            ttk.Frame(page, width=self.px(WIDTH), style="Page.TFrame").pack()
        self._basic_page()
        self._advanced_page([str(h) for h in hosts] if isinstance(hosts, list) else [])
        self._buttons()
        self.warning["text"] = self._short(TOOLS)
        self._show_address("http://192.168.100.100:65535/")
        self.message["text"] = "\n"   # 下の文は 2 行まで出す
        root.update_idletasks()   # 警告が消えても大きさが変わらないよう、出した状態の大きさに決める
        root.geometry(f"{root.winfo_reqwidth()}x{root.winfo_reqheight()}")
        for name, var in self.vars.items():
            var.trace_add("write", lambda *_, n=name: self._changed(n))
        self.hosts.bind("<<Modified>>", self._hosts_changed)
        self.ssl.trace_add("write", lambda *_: self._changed("ssl"))
        self.message["text"] = ""
        self._show_address(None)
        self.refresh()
        self._poll()
        threading.Thread(target=self._watch_address, args=(address,), daemon=True).start()
        self.book.bind("<Destroy>", lambda _: root.after_cancel(self.polling))
        if port_problem or "ssl_port" in self.refresh():
            self.book.select(self.advanced)

    # ---- 見た目 ------------------------------------------------------------
    def px(self, *sizes: int) -> object:
        found = tuple(round(s * self.scale) for s in sizes)
        return found if len(found) > 1 else found[0]

    def _path(self, page: ttk.Frame, name: str, title: str, *, folder: bool = False) -> ttk.Frame:
        """題名、場所の欄、「参照...」。"""
        box = ttk.Frame(page, style="Page.TFrame")
        box.pack(fill="x", pady=(0, self.px(12)))
        box.columnconfigure(0, weight=1)
        ttk.Label(box, text=title, style="Name.TLabel").grid(row=0, column=0, sticky="w")
        self.notes[name] = ttk.Label(box, style="Page.TLabel")
        self.notes[name].grid(row=0, column=0, columnspan=2, sticky="e")
        self._place(box, name, folder=folder).grid(row=1, column=0, columnspan=2, sticky="ew", pady=self.px(3))
        return box

    def _place(self, parent: ttk.Frame, name: str, *, folder: bool = False) -> ttk.Frame:
        """場所の欄と「参照...」。"""
        line = ttk.Frame(parent, style="Page.TFrame")
        entry = ttk.Entry(line, textvariable=self.vars[name], font=self.font)
        browse = ttk.Button(line, text="参照...", command=lambda: self.browse(name, folder=folder))
        browse.pack(side="right", padx=(self.px(8), 0))
        entry.pack(side="left", fill="x", expand=True)
        entry.lift(browse)   # Tab キーは、欄から「参照...」へ移る
        # 空のときに薄く出す文。欄の上に重ね、押されたら欄に渡す
        hint = self.hints[name] = tk.Label(entry, font=self.font, foreground="#6b6b6b", background=WHITE, borderwidth=0, padx=0, pady=0)
        hint.bind("<Button-1>", lambda _: entry.focus_set())
        return line

    def _basic_page(self) -> None:
        self.warning = tk.Label(self.basic, font=self.font, background="#fff4ce", foreground="#5c3d00", anchor="w", justify="left",
                                highlightthickness=1, highlightbackground="#e5c767", wraplength=self.px(WIDTH - 24),
                                padx=self.px(10), pady=self.px(7), text="⚠")
        self.warning.pack(fill="x", pady=(0, self.px(14)))
        self.heading = ttk.Label(self.basic, text="ダウンロードに使うソフトウェア", style="Name.TLabel")
        self.heading.pack(anchor="w", pady=(0, self.px(6)))
        for tool in TOOLS:
            ttk.Separator(self.basic).pack(fill="x")
            row = ttk.Frame(self.basic, padding=(0, self.px(9)), style="Page.TFrame")
            row.pack(fill="x")
            row.columnconfigure(0, minsize=self.px(66))
            row.columnconfigure(1, weight=1)
            ttk.Label(row, text=tool.name, style="Name.TLabel").grid(row=0, column=0, sticky="w")
            ttk.Label(row, text=tool.role, style="Sub.TLabel").grid(row=0, column=1, sticky="w")
            self.notes[tool.key] = ttk.Label(row, style="Page.TLabel")
            self.notes[tool.key].grid(row=0, column=2, sticky="e")
        if self.has_winget:
            ttk.Separator(self.basic).pack(fill="x")
            line = ttk.Frame(self.basic, height=self.px(46), style="Page.TFrame")
            line.pack(fill="x")
            line.pack_propagate(flag=False)   # ボタンが消えても、下の欄を動かさない
            for action in ACTIONS:
                self.buttons[action] = ttk.Button(line, text=action.label,
                                                  style="Primary.TButton" if action in (INSTALL, UPGRADE) else "TButton",
                                                  command=lambda action=action: self.act(action))
            ttk.Checkbutton(self.basic, text="winget で入れたものを、ダウンロードしていないときに自動で更新する",
                            style="Page.TCheckbutton", variable=self.auto).pack(anchor="w")
        ttk.Separator(self.basic).pack(fill="x", pady=self.px(14))
        self._path(self.basic, "download_dir", "動画の保存先", folder=True).pack_configure(pady=0)
        self.address = ttk.Frame(self.basic, style="Page.TFrame")
        ttk.Separator(self.address).pack(fill="x", pady=self.px(14))
        self.qr = tk.Canvas(self.address, background=WHITE, highlightthickness=0)
        self.qr.pack(side="right")
        ttk.Label(self.address, text="スマートフォンなどで開く", style="Name.TLabel").pack(anchor="w")
        self.url = ttk.Label(self.address, style="Link.TLabel", cursor="hand2", takefocus=True)
        self.url.pack(anchor="w", pady=self.px(6))
        for event in ("<Button-1>", "<Return>"):
            self.url.bind(event, lambda _: self.open_link(self.url["text"]))
        self.url_note = ttk.Label(self.address, style="Sub.TLabel", wraplength=self.px(WIDTH - 160))
        self.url_note.pack(anchor="w")
        self.notification = ttk.Frame(self.basic, style="Page.TFrame")
        self.notification.pack(fill="x")
        ttk.Separator(self.notification).pack(fill="x", pady=self.px(14))
        ttk.Label(self.notification, text="スマートフォンへの通知", style="Name.TLabel").pack(anchor="w")
        ttk.Checkbutton(self.notification, text="SSL を有効にする（通知に必要。スマホに証明書を入れる設定が要ります）",
                        style="Page.TCheckbutton", variable=self.ssl).pack(anchor="w", pady=self.px(6))
        self.certificate = ttk.Button(self.notification, text="証明書を入れる画面を開く", command=lambda: self.open_certificate())
        self.certificate.pack(anchor="w")

    def _watch_address(self, address: Callable[[], str | None]) -> None:
        """動いているサーバのアドレスを見続ける。"""
        shown = None
        while True:
            if (now := address()) != shown:
                shown = now
                self.results.put(lambda url=now: self._show_address(url))
                print("INFO: the address shown in the settings:", "none" if now is None else now or "no LAN")
            time.sleep(ADDRESS_POLL)

    def _show_address(self, url: str | None) -> None:
        """LAN から開くアドレスと QR コード。None なら消す。"""
        self.qr.delete("all")
        if url is None:
            self.address.pack_forget()
            return
        self.url["text"] = url
        self.url_note["text"] = ("同じ LAN につないだ端末で、\nQR コードを読み取るか、このアドレスを開きます。" if url else
                                 "LAN につながっていないため、ほかの端末からは開けません。")
        rows = segno.make(url, error="m", micro=False).matrix if url else ()
        dot = max(round(3 * self.scale), 2)
        side = (len(rows) + 8) * dot if rows else 1   # 周りに、点 4 つ分の余白が要る
        self.qr.configure(width=side, height=side)
        for y, row in enumerate(rows, 4):
            for x, dark in enumerate(row, 4):
                if dark:
                    self.qr.create_rectangle(x * dot, y * dot, (x + 1) * dot, (y + 1) * dot, fill="#000000", width=0)
        self.address.pack(fill="x", before=self.notification)

    def _link(self, parent: ttk.Frame, text: str, url: str) -> None:
        link = ttk.Label(parent, text=text, style="Link.TLabel", cursor="hand2", takefocus=True)
        link.pack(side="left")
        for event in ("<Button-1>", "<Return>"):
            link.bind(event, lambda _: self.open_link(url))

    def _advanced_page(self, hosts: list[str]) -> None:
        line = ttk.Frame(self.advanced, style="Page.TFrame")
        line.pack(fill="x")
        ttk.Label(line, text="winget を使わない場合の場所", style="Name.TLabel").pack(side="left")
        self.place_note = ttk.Label(line, style="Page.TLabel", foreground=RED)
        self.place_note.pack(side="right")
        line = ttk.Frame(self.advanced, style="Page.TFrame")
        line.pack(fill="x", pady=(0, self.px(6)))
        ttk.Label(line, text="空なら自動で探します。入手方法: ", style="Sub.TLabel").pack(side="left")
        self._link(line, "Windows 版の手順書", MANUAL)
        for tool in TOOLS:
            row = ttk.Frame(self.advanced, style="Page.TFrame")
            row.pack(fill="x", pady=(0, self.px(6)))
            row.columnconfigure(0, minsize=self.px(66))
            row.columnconfigure(1, weight=1)
            ttk.Label(row, text=tool.name, style="Page.TLabel").grid(row=0, column=0, sticky="w")
            self._place(row, tool.key).grid(row=0, column=1, sticky="ew")
        ttk.Separator(self.advanced).pack(fill="x", pady=self.px(8))
        self._path(self.advanced, "browser", "ログインに使うブラウザ")
        for name, title in NUMBERS:
            low, high = app_config.NUMBERS[name]
            row = ttk.Frame(self.advanced, style="Page.TFrame")
            row.pack(fill="x", pady=(0, self.px(8)))
            row.columnconfigure(0, minsize=self.px(200))
            ttk.Label(row, text=title, style="Name.TLabel").grid(row=0, column=0, sticky="w")
            ttk.Spinbox(row, from_=low, to=high, width=8, font=self.font, textvariable=self.vars[name]).grid(row=0, column=1)
            self.notes[name] = ttk.Label(row, style="Sub.TLabel", wraplength=self.px(260))
            self.notes[name].grid(row=0, column=2, sticky="w", padx=self.px(12))
        ttk.Label(self.advanced, text="この PC の別名", style="Name.TLabel").pack(anchor="w")
        self.hosts = tk.Text(self.advanced, height=2, width=40, relief="solid", borderwidth=1, font=self.font)
        self.hosts.insert("1.0", "\n".join(hosts))
        self.hosts.edit_modified(False)
        self.hosts.bind("<Tab>", self._leave_text)
        self.hosts.pack(fill="x", pady=self.px(3))
        self.notes["allowed_hosts"] = ttk.Label(self.advanced, style="Sub.TLabel")
        self.notes["allowed_hosts"].pack(anchor="w", pady=(0, self.px(8)))
        ttk.Checkbutton(self.advanced, text="ytdlp Server の新しい版が出たら知らせる（1 日 1 回、GitHub に問い合わせる）",
                        style="Page.TCheckbutton", variable=self.check).pack(anchor="w")
        line = ttk.Frame(self.advanced, style="Page.TFrame")
        line.pack(anchor="w", pady=(self.px(3), 0))
        now, latest = self.version, self.latest.get(update_check.APP, "")
        found = update_check.newer(latest, now)
        text = f"新しい版 {latest} があります（今は {now}）" if found else now or "開発中の版（新しい版は確認しません）"
        self.app_note = ttk.Label(line, text=f"ytdlp Server: {text}  ", style="Page.TLabel", foreground=AMBER if found else GREY)
        self.app_note.pack(side="left")
        self._link(line, "GitHub のリリースページ", RELEASES)

    def _buttons(self) -> None:
        self.message = ttk.Label(self.footer, foreground=RED, wraplength=self.px(330))
        self.message.pack(side="left")
        ttk.Button(self.footer, text="キャンセル", command=self.root.destroy).pack(side="right", padx=(self.px(8), 0))
        self.save_button = ttk.Button(self.footer, text="保存して再起動", command=self.save, style="Primary.TButton")
        self.save_button.pack(side="right")
        self.root.bind("<Escape>", lambda _: self.root.destroy())

    @staticmethod
    def _leave_text(event: tk.Event) -> str:
        event.widget.tk_focusNext().focus()   # Tab キーは、文字を入れずに次の欄へ移る
        return "break"

    # ---- 値 ----------------------------------------------------------------
    def values(self) -> dict:
        """画面の値。設定ファイルに書く形。"""
        found = {name: var.get().strip() for name, var in self.vars.items()}
        for name, _ in NUMBERS:
            if found[name].isdecimal():
                found[name] = int(found[name])
        found["allowed_hosts"] = self.hosts.get("1.0", "end").split()
        found["check_updates"], found["auto_update"] = self.check.get(), self.auto.get()
        found["ssl"] = self.ssl.get()
        return {name: found[name] for name in app_config.DEFAULTS}

    def _changed(self, name: str) -> None:
        if name == "port":
            self.port_problem = ""
        if name in ("ssl", "ssl_port"):
            self.ssl_problem = ""
        self.message["text"] = ""
        self.refresh()

    def _hosts_changed(self, _: tk.Event) -> None:
        if self.hosts.edit_modified():
            self.hosts.edit_modified(False)
            self.refresh()

    def refresh(self) -> dict[str, str]:
        """欄の横の表示を、今の値に合わせる。誤りを返す。"""
        values = self.values()
        problems, found = app_config.problems(values), app_config.find_tools(values, self.file.parent)
        if self.port_problem:
            problems["port"] = self.port_problem
        if self.ssl_problem and values["ssl"]:
            problems["ssl_port"] = self.ssl_problem
        # 保存して動かすまでは、証明書を入れる画面を開けない
        self.certificate.state(["!disabled" if self.ssl_saved and values["ssl"] and not self.ssl_problem else "disabled"])
        for tool in TOOLS:
            if found[tool.key]:
                self._note(tool.key, *self._found(tool.key, found[tool.key], chosen=bool(values[tool.key])), problems)
            else:
                self._note(tool.key, "見つかりません", AMBER, problems)
            self.kinds[tool.key] = self._kind(tool.key, found[tool.key])
            if self.busy.get(tool.key):
                self.notes[tool.key].configure(text=self.busy[tool.key], foreground=BLUE)
        self.found = found
        self._show_buttons()
        # 場所の誤りは、欄のある「詳細設定」にも出す
        self.place_note["text"] = next((f"{t.name}: {self.notes[t.key]['text']}" for t in TOOLS if t.key in problems), "")
        for name, (low, high) in app_config.NUMBERS.items():
            self._note(name, f"{low}〜{high}", GREY, problems)
        self._note("allowed_hosts", "IP アドレスと PC 名のほかに使う名前。1 行に 1 つ", GREY, problems)
        for name in ("download_dir", "browser"):
            self._note(name, "", GREY, problems)
        hints = {**found, "download_dir": str(self.file.parent / app_config.DOWNLOAD_NAME), "browser": "自動（Chrome、Edge の順）"}
        for name, hint in self.hints.items():
            hint["text"] = "" if values[name] else hints[name]
            if hint["text"] and not self.vars[name].get():
                hint.place(x=self.px(5), rely=0.5, anchor="w")
            else:
                hint.place_forget()
        self.missing = {f"{t.name}.exe" for t in TOOLS if not found[t.key]}
        if self.missing and not self.busy:
            self.warning["text"] = self._short([t for t in TOOLS if not found[t.key]])
            self.warning.pack(fill="x", pady=(0, self.px(14)), before=self.heading)
        else:
            self.warning.pack_forget()
        return problems

    def _short(self, tools: Iterable[Tool]) -> str:
        """足りないものと、入れ方。"""
        return f"⚠  {'、'.join(f'{t.name}.exe' for t in tools)} が見つかりません。{HOW[0 if self.has_winget else 1]}"

    def _found(self, key: str, path: str, *, chosen: bool) -> tuple[str, str]:
        """見つかった exe の横に出す文と色。版は、分かってから足す。"""
        package = winget.package_of(path)
        text = "winget版" if package else "指定した場所" if chosen else "自動で見つけました"
        now, latest = self._version(key, path), self.latest.get(key, "") if package else ""
        if now is None or (not now and not latest):
            return text, GREEN
        if not now:
            return f"{text}（新しい版があるかは、確認できません）", GREEN
        if not update_check.newer(latest, now):
            return f"{text} {now}", GREEN
        return f"新しい版 {latest} があります（今は {now}）", AMBER

    def _version(self, key: str, path: str) -> str | None:
        """exe の版。調べている間は None。"""
        if (key, path) not in self.versions and Path(path).exists():
            self.versions[key, path] = None

            def look() -> None:
                found = update_check.installed(key, path)

                def show() -> None:
                    self.versions[key, path] = found
                    self.refresh()
                self.results.put(show)
            threading.Thread(target=look, daemon=True).start()
        return self.versions.get((key, path))

    def _kind(self, key: str, path: str) -> str:
        """入れ方。書いてある場所にファイルが無いときも、無いものとして扱う。"""
        if not path or not Path(path).exists():
            return MISSING
        if not winget.package_of(path):
            return OWN
        return OLD if update_check.newer(self.latest.get(key, ""), self.versions.get((key, path)) or "") else CURRENT

    def _targets(self, action: Action) -> list[Tool]:
        return [t for t in TOOLS if self.kinds[t.key] in action.kinds]

    def _show_buttons(self) -> None:
        """今できることのボタンだけを出す。"""
        for button in self.buttons.values():
            button.pack_forget()
        if self.busy:
            return
        for action, button in self.buttons.items():
            if not (targets := self._targets(action)):
                continue
            if action is INSTALL:
                button["text"] = action.label if len(targets) == len(TOOLS) else f"不足分を {action.label}"
            button.state(["disabled" if self.used else "!disabled"])
            button.pack(side="right" if action is REMOVE else "left", padx=(0, 0 if action is REMOVE else self.px(8)))

    def _poll(self) -> None:
        while not self.results.empty():
            self.results.get()()
        used = self.has_winget and not self.busy and any(winget.in_use(p) for p in {self.running, self.found["yt_dlp"]})
        if used != self.used:
            self.used = used
            self.refresh()
            if not self.message["text"] or self.message["text"] == IN_USE:
                self._say(IN_USE if used else "")
        self.polling = self.root.after(POLL, self._poll)

    def _note(self, name: str, text: str, color: str, problems: dict[str, str]) -> None:
        problem = problems.get(name, "")
        if name in app_config.PATHS:   # 場所は欄に見えているので、理由だけを出す
            problem = problem.removesuffix(f": {self.vars[name].get().strip()}")
        self.notes[name].configure(text=problem or text, foreground=RED if problem else color)

    # ---- 操作 --------------------------------------------------------------
    def browse(self, name: str, *, folder: bool) -> None:
        now = self.vars[name].get().strip()
        options = {"parent": self.root, "initialdir": (now if folder else os.path.dirname(now)) or str(self.file.parent)}
        if folder:
            chosen = filedialog.askdirectory(title="動画の保存先", **options)
        else:
            file = next((f"{t.name}.exe" for t in TOOLS if t.key == name), "ブラウザの exe")
            chosen = filedialog.askopenfilename(title=f"{file} を選ぶ", filetypes=[("実行ファイル", "*.exe")], **options)
        if chosen:
            self.vars[name].set(os.path.normpath(chosen))   # Tk は、区切りを / で返す

    def act(self, action: Action) -> None:
        """一覧の下のボタン。当てはまるものを、winget で順に入れる・更新する・消す。"""
        targets = self._targets(action)
        if action.title and not self.confirm(action.title, self._question(action, targets), action.go, "やめる", danger=action is REMOVE):
            return
        paths = {t.key: self.found[t.key] for t in targets}
        running = (self.running, self.found["yt_dlp"])
        self.busy = dict.fromkeys(paths, "待っています")
        self._say("")
        self.refresh()

        def tell(key: str, text: str) -> None:
            def show() -> None:
                self.busy[key] = text
                self.refresh()
            self.results.put(show)

        def change(key: str, path: str) -> list[Path]:
            if action is UPGRADE:
                winget.upgrade(path, *running)
            elif action is REMOVE:
                winget.uninstall(path, *running)
            else:
                return winget.install(key, path if action is REPLACE else "", *running)
            return []

        def work() -> None:
            left, failed = [], {}
            try:
                with winget.idle(*running):   # 途中でダウンロードが始まると、残りを続けられない
                    for key, path in paths.items():
                        tell(key, action.working)
                        try:
                            left += change(key, path)
                            tell(key, "")
                        except Exception as e:  # noqa: BLE001 (1 つが失敗しても、残りを続ける)
                            failed[key] = str(e) if isinstance(e, winget.WingetError) else repr(e)
                            tell(key, "失敗しました")
            except Exception as e:  # noqa: BLE001 (画面が「待っています」のままにならないように)
                failed = dict.fromkeys(paths, str(e) if isinstance(e, winget.WingetError) else repr(e))
            self.results.put(lambda: self._done(action, paths, left, failed))
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _packages(tools: list[Tool], packages: Iterable[str]) -> str:
        return "\n".join(f"{t.name}（{p}）" for t, p in zip(tools, packages, strict=True))

    def _question(self, action: Action, targets: list[Tool]) -> str:
        """確認の文。対象か、消すファイルを並べる。"""
        if action is INSTALL:
            names = self._packages(targets, (winget.PACKAGES[t.key][0] for t in targets))
            return f"不足している次のものを、順にインストールします。\n\n{names}\n\n{TERMS}"
        if action is REMOVE:
            names = self._packages(targets, (winget.package_of(self.found[t.key]) for t in targets))
            return (f"winget で入れた次のものを、この PC から削除します。\n\n{names}\n\n"
                    "もう一度入れるまで、ダウンロードできないことがあります。ほかのアプリで使っている場合は、"
                    "そちらでも使えなくなります。保存した動画と設定は残ります。")
        files = "\n".join(str(p) for t in targets for p in winget.files_of(t.key, self.found[t.key]))
        return (f"{'、'.join(t.name for t in targets)} を winget でインストールした後、\n次のファイルを削除します。"
                f"元には戻せません。\n\n{files}\n\n{TERMS}")

    def _done(self, action: Action, paths: dict[str, str], left: list[Path], failed: dict[str, str]) -> None:
        self.busy = {}
        self.versions = {k: v for k, v in self.versions.items() if k[0] not in paths}   # 版を調べ直す
        problem = ""
        for key in paths:
            if key in failed or action is UPGRADE:
                continue
            self.latest.pop(key, None)   # 配布元で確かめた版。winget には、まだ無いことがある
            if action is not REMOVE:
                try:
                    app_config.forget_tool(self.file, key)   # 消したファイルの場所を、設定に残さない
                except app_config.ConfigError as e:
                    problem = str(e)
                self.vars[key].set("")
        if left:
            problem = f"消せませんでした。自分で消してください: {'、'.join(map(str, left))}"
        if failed:   # 理由が同じものは、まとめて示す
            reason = next(iter(failed.values()))
            names = "、".join(app_config.TOOLS[k] for k, why in failed.items() if why == reason)
            others = "、".join(app_config.TOOLS[k] for k, why in failed.items() if why != reason)
            problem = f"{names}: {reason}" + (f"（{others} も失敗しました）" if others else "")
        self.refresh()
        self._say(problem or action.done, GREEN if not problem else RED)

    def _say(self, text: str, color: str = RED) -> None:
        """画面の下に出す文。"""
        self.message.configure(text=text, foreground=color)

    def save(self) -> None:
        problems = self.refresh()
        if problems:
            self.book.select(self.basic if "download_dir" in problems else self.advanced)
            self._say("赤い文字の項目を直してください")
        elif self.busy:
            self._say("winget の操作が終わるまで、お待ちください")
        elif "yt-dlp.exe" in self.missing:
            self.book.select(self.basic)
            self._say("yt-dlp をインストールしてください" if self.has_winget else "yt-dlp の場所を指定してください")
        elif not self.missing or self.confirm(
                "設定が不足しています", "次のものが見つかりません。このままでは、正しく動作しない可能性があります。\n\n"
                f"{chr(10).join(t.name for t in TOOLS if f'{t.name}.exe' in self.missing)}\n\n{HOW[0 if self.has_winget else 1]}",
                "このまま保存", "設定に戻る"):
            try:
                app_config.save(self.file, self.values())
            except app_config.ConfigError as e:
                self._say(str(e))
                return
            self.saved(self.missing)
            self.root.destroy()

    def confirm(self, title: str, text: str, go: str, stay: str, *, danger: bool = False) -> bool:
        """続けるかを尋ねる。既定は、続けないほう。"""
        box = tk.Toplevel(self.root, background=WHITE)
        box.title(TITLE)
        box.transient(self.root)
        box.resizable(width=False, height=False)
        answer = tk.BooleanVar(box, value=False)
        page = ttk.Frame(box, padding=self.px(20), style="Page.TFrame")
        page.pack(fill="both")
        ttk.Label(page, text=title, style="Name.TLabel", font=("Yu Gothic UI", 12, "bold")).pack(anchor="w")
        ttk.Label(page, text=text, wraplength=self.px(520), style="Page.TLabel").pack(anchor="w", pady=(self.px(10), 0))
        buttons = ttk.Frame(box, padding=self.px(20, 12))
        buttons.pack(fill="x")

        def close(*, yes: bool) -> None:
            answer.set(yes)
            box.destroy()
        ttk.Button(buttons, text=go, style="Danger.TButton" if danger else "Primary.TButton",
                   command=lambda: close(yes=True)).pack(side="right", padx=(self.px(8), 0))
        back = ttk.Button(buttons, text=stay, command=lambda: close(yes=False))
        back.pack(side="right")
        box.bind("<Return>", lambda _: box.focus_get().invoke())
        box.bind("<Escape>", lambda _: close(yes=False))
        box.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - box.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - box.winfo_reqheight()) // 2
        box.geometry(f"+{x}+{y}")
        box.wait_visibility()
        box.grab_set()
        back.focus_set()
        self.root.wait_window(box)
        return answer.get()


def show_existing(title: str = TITLE) -> None:
    """もう開いている設定画面を、手前に出す。"""
    import ctypes  # noqa: PLC0415
    user32 = ctypes.WinDLL("user32")
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.FindWindowW.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p)
    user32.ShowWindow.argtypes = (ctypes.c_void_p, ctypes.c_int)
    user32.SetForegroundWindow.argtypes = (ctypes.c_void_p,)
    if window := user32.FindWindowW(None, title):
        user32.ShowWindow(window, 9)   # 最小化していれば戻す
        user32.SetForegroundWindow(window)


def show(build: Callable[[tk.Tk], object]) -> None:
    """build で作る画面を出し、閉じるまで戻らない。"""
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)   # 拡大した画面でも、文字をぼかさない
    root = tk.Tk()
    root.withdraw()
    build(root)
    icon = Path(getattr(sys, "_MEIPASS", "")) / "web/icons/icon-192.png"
    if icon.is_file():
        root.iconphoto(True, tk.PhotoImage(file=str(icon)))  # noqa: FBT003
    root.eval("tk::PlaceWindow . center")
    root.deiconify()
    root.lift()
    root.focus_force()
    root.mainloop()


def run(file: Path, **options: object) -> None:
    """設定画面を出し、閉じるまで戻らない。"""
    show(lambda root: SettingsWindow(root, file, **options))
