"""設定画面 (Tk)。設定ファイルを読み書きし、保存したら呼び出し元へ知らせる。

画面の部品とファイルの選択には、Windows 標準のものが使われる。
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, ttk
from typing import TYPE_CHECKING

import app_config
import update_check
import winget

if TYPE_CHECKING:
    from collections.abc import Callable

TITLE = "ytdlp Server の設定"
WHITE, GREY, RED, GREEN, AMBER, BLUE = "#ffffff", "#5a5a5a", "#b3261e", "#0f6b2f", "#8a4b00", "#0b5cad"
IN_USE = "ダウンロード中は、入れ替えができません"
WORKING = "winget で入れています…"
SHORT_OF = ("依存パッケージが不足する場合、正しく動作しない可能性があります。\n"
            "入手先よりバイナリを取得してください。")


@dataclass(frozen=True)
class Tool:
    key: str
    name: str
    site: str
    url: str
    file: str


# 配布ファイルへの直接のリンクは、版で変わるため使わない
TOOLS = (
    Tool("yt_dlp", "yt-dlp", "GitHub のリリースページ", "https://github.com/yt-dlp/yt-dlp/releases/latest", "yt-dlp.exe"),
    Tool("ffmpeg", "ffmpeg", "ffmpeg.org", "https://ffmpeg.org/download.html",
         "Windows 用ビルド（ffmpeg-release-essentials.zip など）"),
    Tool("deno", "deno", "GitHub のリリースページ", "https://github.com/denoland/deno/releases/latest",
         "deno-x86_64-pc-windows-msvc.zip"),
)
RELEASES = "https://github.com/nekono-dev/ytdlpServer/releases/latest"
INSTALL, REPLACE, UPGRADE = "winget でインストール", "winget版に変更", "更新"
POLL = 200   # 別のスレッドの結果を受け取る間隔 (ミリ秒)
NUMBERS = (("port", "ポート番号"), ("max_downloads", "同時にダウンロードする数"), ("retry_count", "失敗したときに試す回数"))


class SettingsWindow:
    def __init__(self, root: tk.Tk, file: Path, *, saved: Callable[[set[str]], None],
                 open_link: Callable[[str], None], port_problem: str = "",
                 latest: dict[str, str] | None = None, version: str = "") -> None:
        """saved は保存した後に呼ぶ。引数は、無いまま使うと決めた exe の名前。

        latest は、最後に確認した最新の版。version は、このアプリの版。
        """
        self.root, self.file, self.saved, self.open_link = root, file, saved, open_link
        self.scale = root.winfo_fpixels("1i") / 96   # 画面の拡大率
        self.port_problem = port_problem
        start = app_config.read_for_edit(file)
        hosts = start["allowed_hosts"]
        self.check = tk.BooleanVar(root, start["check_updates"] is not False)
        self.latest, self.version = (latest or {}) if self.check.get() else {}, version
        self.versions: dict[tuple[str, str], str | None] = {}   # 項目と場所ごとの、今の版。None は調べている間
        self.results: queue.Queue[Callable[[], None]] = queue.Queue()   # 別のスレッドから、画面のスレッドに頼むこと
        self.auto = tk.BooleanVar(root, start["auto_update"] is True)
        self.has_winget = bool(winget.executable())
        self.busy, self.used = "", False   # 入れ替えている項目と、yt-dlp が動いているか
        self.actions: dict[str, tuple[ttk.Button, str]] = {}   # 行の右下のボタンと、押したときに行うこと
        self.running = app_config.find_tools(start, file.parent)["yt_dlp"]   # 常駐する側が使っている yt-dlp
        self.vars = {name: tk.StringVar(root, str(value)) for name, value in start.items()
                     if name not in ("allowed_hosts", "check_updates", "auto_update")}
        self.notes: dict[str, ttk.Label] = {}   # 項目の横に出す、状態や誤り
        self.hints: dict[str, tk.Label] = {}
        self._styles()
        root.title(TITLE)
        root.resizable(width=False, height=False)
        self.footer = ttk.Frame(root, padding=self.px(16, 12))
        self.footer.pack(side="bottom", fill="x")
        self.book = ttk.Notebook(root)
        self.book.pack(fill="both", expand=True, padx=self.px(16), pady=(self.px(12), 0))
        self.basic, self.advanced = (ttk.Frame(self.book, padding=self.px(16), style="Page.TFrame") for _ in range(2))
        self.book.add(self.basic, text="基本", padding=0)
        self.book.add(self.advanced, text="詳細設定", padding=0)
        self._basic_page()
        self._advanced_page([str(h) for h in hosts] if isinstance(hosts, list) else [])
        self._buttons()
        self.message["text"] = "\n"   # 下の文は 2 行まで出す
        root.update_idletasks()   # 警告が消えても大きさが変わらないよう、出した状態の大きさに決める
        root.geometry(f"{root.winfo_reqwidth()}x{root.winfo_reqheight()}")
        for name, var in self.vars.items():
            var.trace_add("write", lambda *_, n=name: self._changed(n))
        self.hosts.bind("<<Modified>>", self._hosts_changed)
        self.message["text"] = ""
        self.refresh()
        self._poll()
        self.book.bind("<Destroy>", lambda _: root.after_cancel(self.polling))
        if port_problem:
            self.book.select(self.advanced)

    # ---- 見た目 ------------------------------------------------------------
    def px(self, *sizes: int) -> object:
        found = tuple(round(s * self.scale) for s in sizes)
        return found if len(found) > 1 else found[0]

    def _styles(self) -> None:
        style, font = ttk.Style(self.root), ("Yu Gothic UI", 9)
        self.font = font
        style.configure(".", font=font)
        style.configure("Page.TFrame", background=WHITE)
        style.configure("Page.TButton", background=WHITE)
        style.configure("Page.TCheckbutton", background=WHITE)
        for name, options in {"Page": {}, "Name": {"font": (*font, "bold")}, "Sub": {"foreground": GREY},
                              "Link": {"foreground": BLUE, "font": (*font, "underline")}}.items():
            style.configure(f"{name}.TLabel", background=WHITE, **options)

    def _path(self, page: ttk.Frame, name: str, title: str, *, folder: bool = False) -> ttk.Frame:
        """題名、場所の欄、「参照...」。"""
        box = ttk.Frame(page, style="Page.TFrame")
        box.pack(fill="x", pady=(0, self.px(14)))
        box.columnconfigure(0, weight=1)
        ttk.Label(box, text=title, style="Name.TLabel").grid(row=0, column=0, sticky="w")
        self.notes[name] = ttk.Label(box, style="Page.TLabel")
        self.notes[name].grid(row=0, column=0, columnspan=2, sticky="e")
        entry = ttk.Entry(box, textvariable=self.vars[name], width=72, font=self.font)
        entry.grid(row=1, column=0, sticky="ew", pady=self.px(3))
        # 空のときに薄く出す文。欄の上に重ね、押されたら欄に渡す
        hint = self.hints[name] = tk.Label(entry, font=self.font, foreground="#6b6b6b", background=WHITE, borderwidth=0, padx=0, pady=0)
        hint.bind("<Button-1>", lambda _: entry.focus_set())
        browse = ttk.Button(box, text="参照...", style="Page.TButton", command=lambda: self.browse(name, folder=folder))
        browse.grid(row=1, column=1, padx=(self.px(8), 0))
        return box

    def _basic_page(self) -> None:
        self.warning = tk.Label(self.basic, font=self.font, background="#fff4ce", foreground="#5c3d00", anchor="w", justify="left",
                                highlightthickness=1, highlightbackground="#e5c767",
                                padx=self.px(10), pady=self.px(7), text="⚠")
        self.warning.pack(fill="x", pady=(0, self.px(14)))
        for tool in TOOLS:
            box = self._path(self.basic, tool.key, tool.name)
            line = ttk.Frame(box, style="Page.TFrame")
            line.grid(row=2, column=0, columnspan=2, sticky="ew")
            ttk.Label(line, text="入手先: ", style="Sub.TLabel").pack(side="left")
            self._link(line, tool.site, tool.url)
            ttk.Label(line, text=f" の {tool.file}", style="Sub.TLabel").pack(side="left")
            button = ttk.Button(line, text=INSTALL, style="Page.TButton", command=lambda key=tool.key: self.act(key))
            button.pack(side="right", padx=(self.px(12), 0))   # 出さないときも、場所は空けておく
            self.actions[tool.key] = (button, "")
        ttk.Separator(self.basic).pack(fill="x", pady=(0, self.px(14)))
        self._path(self.basic, "download_dir", "動画の保存先", folder=True).pack_configure(pady=0)

    def _link(self, parent: ttk.Frame, text: str, url: str) -> None:
        link = ttk.Label(parent, text=text, style="Link.TLabel", cursor="hand2", takefocus=True)
        link.pack(side="left")
        for event in ("<Button-1>", "<Return>"):
            link.bind(event, lambda _: self.open_link(url))

    def _advanced_page(self, hosts: list[str]) -> None:
        self._path(self.advanced, "browser", "ログインに使うブラウザ")
        for name, title in NUMBERS:
            low, high = app_config.NUMBERS[name]
            row = ttk.Frame(self.advanced, style="Page.TFrame")
            row.pack(fill="x", pady=(0, self.px(14)))
            row.columnconfigure(0, minsize=self.px(200))
            ttk.Label(row, text=title, style="Name.TLabel").grid(row=0, column=0, sticky="w")
            ttk.Spinbox(row, from_=low, to=high, width=8, font=self.font, textvariable=self.vars[name]).grid(row=0, column=1)
            self.notes[name] = ttk.Label(row, style="Sub.TLabel", wraplength=self.px(260))
            self.notes[name].grid(row=0, column=2, sticky="w", padx=self.px(12))
        ttk.Label(self.advanced, text="この PC の別名", style="Name.TLabel").pack(anchor="w")
        self.hosts = tk.Text(self.advanced, height=3, width=40, relief="solid", borderwidth=1, font=self.font)
        self.hosts.insert("1.0", "\n".join(hosts))
        self.hosts.edit_modified(False)
        self.hosts.bind("<Tab>", self._leave_text)
        self.hosts.pack(fill="x", pady=self.px(3))
        self.notes["allowed_hosts"] = ttk.Label(self.advanced, style="Sub.TLabel")
        self.notes["allowed_hosts"].pack(anchor="w", pady=(0, self.px(14)))
        ttk.Checkbutton(self.advanced, text="新しい版が出たら知らせる（1 日 1 回、GitHub と gyan.dev に問い合わせる）",
                        style="Page.TCheckbutton", variable=self.check).pack(anchor="w")
        ttk.Checkbutton(self.advanced, text="winget で入れたものを、ダウンロードしていないときに自動で更新する",
                        style="Page.TCheckbutton", variable=self.auto).pack(anchor="w", pady=(self.px(3), 0))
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
        self.save_button = ttk.Button(self.footer, text="保存して再起動", command=self.save, default="active")
        self.save_button.pack(side="right", ipadx=self.px(8))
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
        return {name: found[name] for name in app_config.DEFAULTS}

    def _changed(self, name: str) -> None:
        if name == "port":
            self.port_problem = ""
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
        for tool in TOOLS:
            if found[tool.key]:
                self._note(tool.key, *self._found(tool.key, found[tool.key], chosen=bool(values[tool.key])), problems)
            else:
                self._note(tool.key, WORKING if self.busy == tool.key else "見つかりません", AMBER, problems)
            self._show_action(tool.key, found[tool.key])
        self.found = found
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
        if self.missing:
            names = "、".join(f"{t.name}.exe" for t in TOOLS if not found[t.key])
            self.warning["text"] = f"⚠  {names} が見つかりません。入手して、場所を選んでください。"
            self.warning.pack(fill="x", pady=(0, self.px(14)), before=self.basic.winfo_children()[1])
        else:
            self.warning.pack_forget()
        return problems

    def _found(self, key: str, path: str, *, chosen: bool) -> tuple[str, str]:
        """見つかった exe の横に出す文と色。版は、分かってから足す。"""
        text = "winget版を使います" if winget.package_of(path) else "指定した場所を使います" if chosen else "自動で見つけました"
        now, latest = self._version(key, path), self.latest.get(key, "")
        if self.busy == key:
            return WORKING, GREY
        if now is None or (not now and not latest):
            return text, GREEN
        if not now:
            return f"{text}（新しい版があるかは、確認できません）", GREEN
        if not update_check.newer(latest, now):
            return f"{text}（{now}）", GREEN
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

    def _show_action(self, key: str, path: str) -> None:
        """行の右下に、今できることのボタンを出す。"""
        button, _ = self.actions[key]
        if not path:
            action = INSTALL
        elif not winget.package_of(path):
            action = REPLACE
        else:
            action = UPGRADE if update_check.newer(self.latest.get(key, ""), self.versions.get((key, path)) or "") else ""
        if not self.has_winget or not Path(path or ".").exists():
            action = ""
        self.actions[key] = (button, action)
        if action:
            button.configure(text=action)
            button.state(["disabled" if self.busy or self.used else "!disabled"])
            button.pack(side="right", padx=(self.px(12), 0))
        else:
            button.pack_forget()

    def _poll(self) -> None:
        while not self.results.empty():
            self.results.get()()
        used = self.has_winget and not self.busy and any(winget.in_use(p) for p in {self.running, self.found["yt_dlp"]})
        if used != self.used:
            self.used = used
            self.refresh()
            if not self.message["text"] or self.message["text"] == IN_USE:
                self.message["text"] = IN_USE if used else ""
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

    def act(self, key: str) -> None:
        """行の右下のボタン。winget で入れる・置き換える・更新する。"""
        action, path = self.actions[key][1], self.found[key]
        name, package = app_config.TOOLS[key], winget.PACKAGES[key][0]
        terms = f"続けると、winget と {name} の利用条件に同意したことになります。"
        if action == INSTALL and not self.confirm(
                f"winget で {name} をインストールしますか？", f"{package} をインストールします。\n{terms}", "インストール", "やめる"):
            return
        files = "\n".join(map(str, winget.files_of(key, path)))
        if action == REPLACE and not self.confirm(
                f"{name} を winget版に変更しますか？",
                f"{package} をインストールした後、次のファイルを削除します。元には戻せません。\n\n{files}\n\n{terms}", "変更", "やめる"):
            return
        self.busy = key
        self.message["text"] = ""
        self.refresh()

        def work() -> None:
            left, reason = [], ""
            try:
                if action == UPGRADE:
                    winget.upgrade(path, self.running, self.found["yt_dlp"])
                else:
                    left = winget.install(key, path, self.running, self.found["yt_dlp"])
            except winget.WingetError as e:
                reason = f"{name}: {e}"
            except Exception as e:  # noqa: BLE001 (画面が「入れています」のままにならないように)
                reason = f"{name}: {e!r}"
            self.results.put(lambda: self._done(key, action, left, reason))
        threading.Thread(target=work, daemon=True).start()

    def _done(self, key: str, action: str, left: list[Path], reason: str) -> None:
        self.busy = ""
        self.versions = {k: v for k, v in self.versions.items() if k[0] != key}   # 版を調べ直す
        if not reason and action != UPGRADE:
            self.latest.pop(key, None)   # 配布元で確かめた版。winget には、まだ無いことがある
            try:
                app_config.forget_tool(self.file, key)   # 消したファイルの場所を、設定に残さない
            except app_config.ConfigError as e:
                reason = str(e)
            self.vars[key].set("")
        if left:
            reason = f"消せませんでした。自分で消してください: {'、'.join(map(str, left))}"
        self.refresh()
        self.message["text"] = reason

    def save(self) -> None:
        problems = self.refresh()
        if problems:
            on_basic = set(problems) & {*app_config.TOOLS, "download_dir"}
            self.book.select(self.basic if on_basic else self.advanced)
            self.message["text"] = "赤い文字の項目を直してください"
        elif "yt-dlp.exe" in self.missing:
            self.book.select(self.basic)
            self.message["text"] = "yt-dlp.exe を指定してください"
        elif not self.missing or self.confirm("設定が不足しています", SHORT_OF, "このまま保存", "設定に戻る"):
            try:
                app_config.save(self.file, self.values())
            except app_config.ConfigError as e:
                self.message["text"] = str(e)
                return
            self.saved(self.missing)
            self.root.destroy()

    def confirm(self, title: str, text: str, go: str, stay: str) -> bool:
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
        ttk.Button(buttons, text=go, command=lambda: close(yes=True)).pack(side="right", padx=(self.px(8), 0))
        back = ttk.Button(buttons, text=stay, command=lambda: close(yes=False), default="active")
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


def show_existing() -> None:
    """もう開いている設定画面を、手前に出す。"""
    import ctypes  # noqa: PLC0415
    user32 = ctypes.WinDLL("user32")
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.FindWindowW.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p)
    user32.ShowWindow.argtypes = (ctypes.c_void_p, ctypes.c_int)
    user32.SetForegroundWindow.argtypes = (ctypes.c_void_p,)
    if window := user32.FindWindowW(None, TITLE):
        user32.ShowWindow(window, 9)   # 最小化していれば戻す
        user32.SetForegroundWindow(window)


def run(file: Path, **options: object) -> None:
    """画面を出し、閉じるまで戻らない。"""
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)   # 拡大した画面でも、文字をぼかさない
    root = tk.Tk()
    root.withdraw()
    SettingsWindow(root, file, **options)
    icon = Path(getattr(sys, "_MEIPASS", "")) / "web/icons/icon-192.png"
    if icon.is_file():
        root.iconphoto(True, tk.PhotoImage(file=str(icon)))  # noqa: FBT003
    root.eval("tk::PlaceWindow . center")
    root.deiconify()
    root.lift()
    root.focus_force()
    root.mainloop()
