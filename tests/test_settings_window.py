"""設定画面 (settings_window.py)。画面を出せる環境だけで動く。

SCREENSHOTS にフォルダを渡すと、画面の写しを置く。
"""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

SRC = [str(ROOT / "services" / p) for p in ("windows/src", "worker/src", "common")]
SHOTS = os.environ.get("SCREENSHOTS", "")
EXE = ".exe" if os.name == "nt" else ""
try:
    import tkinter as tk
    tk.Tk().destroy()
except (ImportError, RuntimeError, Exception) as e:  # noqa: BLE001 (部品が無いか、画面が無い)
    raise unittest.SkipTest(f"画面を出せない: {e}") from e


class SettingsWindowTest(unittest.TestCase):
    def setUp(self) -> None:
        sys.path[:0] = SRC
        self.addCleanup(lambda: [sys.path.remove(p) for p in SRC])
        # ほかのテストが、Docker 版の動作に変えたまま残す (helpers.py)。その動作では、版を調べる起動が
        # 1 つずつにならない。Windows は、壊れた exe を同時に起動すると、起動した側のプロセスごと落ちることがある
        sys.modules.pop("ytdlp_process", None)
        self.assertEqual(__import__("ytdlp_process").WINDOWS, os.name == "nt")
        self.c, self.w = __import__("app_config"), __import__("settings_window")
        self.app = Path(tempfile.mkdtemp(prefix="設定 "))
        self.file = self.app / "config.toml"
        patch = mock.patch.dict(os.environ, {"PATH": "", "LOCALAPPDATA": str(self.app / "local"), "ProgramFiles": ""})
        patch.start()
        self.addCleanup(patch.stop)
        self.saved, self.opened = [], []

    def tool(self, *names: str) -> None:
        for name in names:
            (self.app / f"{name}{EXE}").write_text("")

    def open(self, **options: object) -> object:
        root = tk.Tk()
        self.addCleanup(lambda: root.winfo_exists() and root.destroy() if self.alive(root) else None)
        window = self.w.SettingsWindow(root, self.file, saved=self.saved.append, open_link=self.opened.append, **options)
        root.update()
        return window

    @staticmethod
    def alive(root: tk.Tk) -> bool:
        try:
            return bool(root.winfo_exists())
        except tk.TclError:
            return False

    def shot(self, window: object, name: str) -> None:
        if not SHOTS:
            return
        from PIL import ImageGrab
        root = window.root
        for shown in (root, *(c for c in root.winfo_children() if isinstance(c, tk.Toplevel))):
            shown.attributes("-topmost", True)   # ほかの窓が重なって写らないように
        root.update()
        x, y = root.winfo_rootx(), root.winfo_rooty()
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        ImageGrab.grab((max(x - 10, 0), max(y - 40, 0), x + root.winfo_width() + 10, y + root.winfo_height() + 10)).save(
            Path(SHOTS) / f"{name}.png")

    def note(self, window: object, name: str) -> str:
        return str(window.notes[name]["text"])

    def test_nothing_found_cannot_be_saved(self) -> None:
        w = self.open()
        self.assertIn("yt-dlp.exe、ffmpeg.exe、deno.exe が見つかりません", w.warning["text"])
        self.assertTrue(w.warning.winfo_ismapped())
        self.shot(w, "1-nothing")
        w.save()
        self.assertIn("「詳細設定」で場所を指定してください", w.warning["text"])
        self.assertEqual(w.message["text"], "yt-dlp の場所を指定してください")
        self.assertEqual((self.saved, self.file.exists()), ([], False))

    def test_found_tools_are_shown_and_saved_as_automatic(self) -> None:
        self.tool("yt-dlp", "ffmpeg", "deno")
        w = self.open()
        self.assertFalse(w.warning.winfo_ismapped())
        self.assertEqual(self.note(w, "deno"), "自動で見つけました")
        self.assertEqual(w.hints["deno"]["text"], str(self.app / f"deno{EXE}"))
        self.shot(w, "2-found")
        w.vars["port"].set("8081")
        w.hosts.insert("1.0", "media.example.com\nb\n")
        w.save()
        self.assertEqual(self.saved, [set()])
        self.assertFalse(self.alive(w.root))
        self.assertEqual(self.c.read_for_edit(self.file),
                         {**self.c.DEFAULTS, "port": 8081, "allowed_hosts": ["media.example.com", "b"]})

    def test_missing_needs_confirmation(self) -> None:
        self.tool("yt-dlp", "ffmpeg")
        w = self.open()
        self.assertIn("  deno.exe が見つかりません", w.warning["text"])

        def answer(text: str) -> None:
            (box,) = [c for c in w.root.winfo_children() if isinstance(c, tk.Toplevel)]
            self.shot(w, "4-confirm")
            labels = [c for c in self.all(box) if c.winfo_class() in ("TLabel", "TButton")]
            self.assertIn("設定が不足しています", [str(c["text"]) for c in labels])
            next(c for c in labels if str(c["text"]) == text).invoke()
        w.root.after(300, answer, "設定に戻る")
        w.save()
        self.assertEqual((self.saved, self.alive(w.root)), ([], True))
        w.root.after(300, answer, "このまま保存")
        w.save()
        self.assertEqual(self.saved, [{"deno.exe"}])

    def all(self, widget: tk.Misc) -> list:
        return [x for c in widget.winfo_children() for x in (c, *self.all(c))]

    def test_wrong_values_are_shown_beside_the_field(self) -> None:
        self.tool("yt-dlp", "ffmpeg", "deno")
        w = self.open()
        w.vars["max_downloads"].set("11")
        w.hosts.insert("1.0", "http://x")
        w.root.update()
        w.save()
        self.assertEqual(w.book.select(), str(w.advanced))
        self.assertIn("1 から 10 まで", self.note(w, "max_downloads"))
        self.assertIn("名前だけ", self.note(w, "allowed_hosts"))
        self.shot(w, "3-advanced")
        w.vars["deno"].set(str(self.app / "無い.exe"))
        w.save()
        self.assertEqual(w.book.select(), str(w.advanced))
        self.assertEqual((self.note(w, "deno"), w.place_note["text"]), ("ファイルがありません", "deno: ファイルがありません"))
        self.assertEqual(self.saved, [])

    def test_port_in_use_is_shown_until_changed(self) -> None:
        self.tool("yt-dlp", "ffmpeg", "deno")
        w = self.open(port_problem="8080 番は使えません")
        self.assertEqual(w.book.select(), str(w.advanced))
        self.assertEqual(self.note(w, "port"), "8080 番は使えません")
        w.vars["port"].set("8081")
        self.assertEqual(self.note(w, "port"), "1〜65535")

    def test_browse_and_links(self) -> None:
        w = self.open()
        self.tool("mine")
        chosen = str(self.app / f"mine{EXE}")
        with mock.patch.object(self.w.filedialog, "askopenfilename", return_value=chosen.replace("\\", "/")):
            w.browse("yt_dlp", folder=False)
        self.assertEqual((w.vars["yt_dlp"].get(), self.note(w, "yt_dlp")), (chosen, "指定した場所"))
        with mock.patch.object(self.w.filedialog, "askdirectory", return_value=""):
            w.browse("download_dir", folder=True)
        self.assertEqual(w.vars["download_dir"].get(), "", "取り消したら変えない")
        for link in [c for c in self.all(w.advanced) if str(c.cget("style") if "style" in c.keys() else "") == "Link.TLabel"]:
            link.event_generate("<Button-1>")
        self.assertEqual(self.opened, [self.w.MANUAL, self.w.RELEASES])

    def until(self, window: object, condition: object) -> None:
        end = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), end, [self.note(window, t.key) for t in self.w.TOOLS])
            window.root.update()
            time.sleep(0.02)

    def with_winget(self, *names: str) -> None:
        """winget が使えて、names が winget で入っていることにする。"""
        g = self.w.winget
        self.used = mock.patch.object(g, "in_use", return_value=False).start()
        mock.patch.object(g, "executable", return_value="winget").start()
        mock.patch.object(self.w.update_check, "installed", lambda key, _: self.have.get(key, "")).start()
        self.addCleanup(mock.patch.stopall)
        for name in names:
            self.put(name)

    def put(self, name: str) -> Path:
        key = name.replace("-", "_")
        folder = self.app / "local/Microsoft/WinGet/Packages" / f"{self.w.winget.PACKAGES[key][0]}_Microsoft.Winget.Source_x"
        folder.mkdir(parents=True)
        (folder / f"{name}{EXE}").write_text("")
        return folder / f"{name}{EXE}"

    def buttons(self, window: object) -> list[str]:
        """出ているボタンの文。押せなければ、かっこを付ける。"""
        window.root.update()
        return [f"({b['text']})" if b.instate(["disabled"]) else str(b["text"]) for b in window.buttons.values() if b.winfo_ismapped()]

    def press(self, window: object, action: str, answer: str, shot: str = "") -> str:
        """ボタンを押し、確認に答える。確認の文を返す。"""
        seen = []

        def reply() -> None:
            (box,) = [c for c in window.root.winfo_children() if isinstance(c, tk.Toplevel)]
            if shot:
                self.shot(window, shot)
            parts = [c for c in self.all(box) if c.winfo_class() in ("TLabel", "TButton")]
            seen.extend(str(c["text"]) for c in parts)
            next(c for c in parts if str(c["text"]) == answer).invoke()
        window.root.after(300, reply)
        window.buttons[getattr(self.w, action)].invoke()
        return "\n".join(seen)

    def test_buttons_follow_how_the_tools_were_installed(self) -> None:
        self.have = {"yt_dlp": "2026.10.26", "deno": "2.9.10"}
        self.with_winget("yt-dlp")
        self.tool("deno")
        w = self.open(latest={"yt_dlp": "2026.12.12", "deno": "2.9.10", "app": "1.4"}, version="1.3")
        size = w.root.geometry()
        shown = ["不足分を winget でインストール", "winget で更新", "winget版に変更", "winget版をアンインストール"]
        self.until(w, lambda: self.buttons(w) == shown)
        self.assertEqual([self.note(w, k) for k in ("yt_dlp", "ffmpeg", "deno")],
                         ["新しい版 2026.12.12 があります（今は 2026.10.26）", "見つかりません", "自動で見つけました 2.9.10"])
        self.assertIn("まとめて入れられます", w.warning["text"])
        self.assertIn("新しい版 1.4 があります（今は 1.3）", w.app_note["text"])
        self.shot(w, "5-mixed")
        self.used.return_value = True
        self.until(w, lambda: self.buttons(w) == [f"({b})" for b in shown])
        self.assertEqual(w.message["text"], self.w.IN_USE)
        self.shot(w, "6-in-use")
        self.used.return_value = False
        self.until(w, lambda: self.buttons(w) == shown)
        self.assertEqual(w.message["text"], "")

        def upgrade(path: str, *running: str) -> None:
            self.assertIn(path, running)
            self.have["yt_dlp"] = "2026.12.12"
        with mock.patch.object(self.w.winget, "upgrade", upgrade):
            w.buttons[self.w.UPGRADE].invoke()
            self.assertEqual((self.note(w, "yt_dlp"), self.buttons(w)), ("待っています", []))
            w.save()
            self.assertIn("終わるまで", w.message["text"])
            self.until(w, lambda: self.note(w, "yt_dlp") == "winget版 2026.12.12")
        self.assertEqual((w.message["text"], w.root.geometry()), ("更新しました", size))
        w.book.select(w.advanced)
        self.shot(w, "7-advanced-update")

    def test_install_takes_only_what_is_missing_and_goes_on_after_a_failure(self) -> None:
        self.have = {"yt_dlp": "2026.12.12", "ffmpeg": "9.1", "deno": "2.9.10"}
        self.with_winget("yt-dlp")
        self.file.write_text(f"deno = '{self.app / '無い.exe'}'\n", encoding="utf-8")
        w, seen, go = self.open(), [], threading.Event()

        def install(key: str, old: str, *_: str) -> list:
            go.wait(10)
            go.clear()
            seen.append((key, old))
            if len(seen) == 1:
                raise self.w.winget.WingetError("通信できません (0x80072EE7)")
            self.put(key.replace("_", "-"))
            return []
        with mock.patch.object(self.w.winget, "install", install):
            self.press(w, "INSTALL", "やめる")
            self.assertEqual(seen, [])
            text = self.press(w, "INSTALL", "インストール", "8-install")
            self.assertIn("ffmpeg（Gyan.FFmpeg.Essentials）\ndeno（DenoLand.Deno）", text)
            self.assertNotIn("yt-dlp", text)
            self.assertIn("同意", text)
            self.until(w, lambda: self.note(w, "ffmpeg") == "入れています…")
            self.assertEqual(self.note(w, "deno"), "待っています")
            self.shot(w, "9-installing")
            go.set()
            self.until(w, lambda: self.note(w, "deno") == "入れています…")
            self.assertEqual(self.note(w, "ffmpeg"), "失敗しました")
            go.set()
            self.until(w, lambda: self.note(w, "deno") == "winget版 2.9.10")
        self.assertEqual(seen, [("ffmpeg", ""), ("deno", "")])
        self.assertEqual(w.message["text"], "ffmpeg: 通信できません (0x80072EE7)")
        self.assertEqual((w.vars["deno"].get(), self.c.read_for_edit(self.file)["deno"]), ("", ""), "無い場所の指定を残さない")
        self.assertEqual(self.buttons(w), ["不足分を winget でインストール", "winget版をアンインストール"])

    def test_replace_asks_first_and_forgets_the_old_places(self) -> None:
        self.have = {"yt_dlp": "2026.12.06", "deno": "2.9.10"}
        self.with_winget("ffmpeg")
        self.tool("deno")
        mine = self.app / f"mine{EXE}"
        mine.write_text("")
        self.file.write_text(f"yt_dlp = '{mine}'\nport = 81\n", encoding="utf-8")
        w = self.open(latest={"yt_dlp": "2026.12.12"})
        asked = []

        def install(key: str, old: str, *_: str) -> list:
            asked.append((key, old))
            self.put(key.replace("_", "-"))
            Path(old).unlink()
            return [Path("C:/x/deno.exe")] if key == "deno" else []
        with mock.patch.object(self.w.winget, "install", install):
            self.press(w, "REPLACE", "やめる")
            self.assertEqual(asked, [])
            text = self.press(w, "REPLACE", "変更", "10-replace")
            self.assertIn(f"{mine}\n{self.app / f'deno{EXE}'}\n", text)
            self.assertIn("同意", text)
            self.until(w, lambda: self.note(w, "yt_dlp") == "winget版 2026.12.06")
        self.assertEqual(asked, [("yt_dlp", str(mine)), ("deno", str(self.app / f"deno{EXE}"))])
        self.assertIn("自分で消してください", w.message["text"])
        saved = self.c.read_for_edit(self.file)
        self.assertEqual((w.vars["yt_dlp"].get(), saved["yt_dlp"], saved["port"]), ("", "", 81), "保存を押さなくても、消した場所を残さない")

    def test_remove_takes_only_the_winget_ones(self) -> None:
        self.have = {}
        self.with_winget("ffmpeg", "deno")
        self.tool("yt-dlp")
        w = self.open()
        self.shot(w, "11-before-remove")
        with mock.patch.object(self.w.winget, "uninstall", lambda path, *_: Path(path).unlink()):
            text = self.press(w, "REMOVE", "アンインストール", "12-remove")
            self.assertIn("\nffmpeg（Gyan.FFmpeg.Essentials）\ndeno（DenoLand.Deno）\n", text)
            self.assertIn("ほかのアプリ", text)
            self.until(w, lambda: w.message["text"] == "アンインストールしました")
        self.assertEqual([self.note(w, k) for k in ("yt_dlp", "ffmpeg", "deno")], ["自動で見つけました", *["見つかりません"] * 2])

    def test_nothing_starts_while_in_use(self) -> None:
        self.have = {}
        self.with_winget("yt-dlp", "deno")
        w = self.open()
        with mock.patch.object(self.w.winget, "idle", side_effect=self.w.winget.InUseError("使用中です。")):
            self.press(w, "REMOVE", "アンインストール")
            self.until(w, lambda: w.message["text"] == "yt-dlp、deno: 使用中です。")
        self.assertEqual(self.note(w, "deno"), "winget版")

    def test_no_buttons_without_winget(self) -> None:
        self.tool("deno")
        self.have = {}
        self.with_winget()
        with mock.patch.object(self.w.winget, "executable", return_value=""):
            w = self.open()
        self.assertEqual(self.buttons(w), [])
        self.shot(w, "13-no-winget")

    def test_address_is_shown_only_while_the_server_runs(self) -> None:
        self.tool("yt-dlp", "ffmpeg", "deno")
        now = [None]
        with mock.patch.object(self.w, "ADDRESS_POLL", 0.05):
            w = self.open(address=lambda: now[0])
            size = w.root.geometry()
            self.assertFalse(w.address.winfo_ismapped())
            now[0] = "http://192.168.1.10:8080/"
            self.until(w, w.address.winfo_ismapped)
            self.assertEqual(w.url["text"], now[0])
            self.assertGreater(len(w.qr.find_all()), 200)
            self.shot(w, "14-address")
            w.url.event_generate("<Button-1>")
            self.assertEqual(self.opened, [now[0]])
            now[0] = ""
            self.until(w, lambda: "つながっていない" in w.url_note["text"])
            self.assertEqual(len(w.qr.find_all()), 0)
            now[0] = None
            self.until(w, lambda: not w.address.winfo_ismapped())
            self.assertEqual(w.root.geometry(), size)

    def test_only_the_app_is_not_told_when_the_check_is_off(self) -> None:
        self.have = {"yt_dlp": "1.0", "deno": "1.0"}
        self.with_winget("yt-dlp", "ffmpeg")
        self.tool("deno")
        self.file.write_text("check_updates = false\n", encoding="utf-8")
        w = self.open(latest=dict.fromkeys(("yt_dlp", "deno", "app"), "1.1"), version="1.0")
        self.until(w, lambda: self.note(w, "yt_dlp") == "新しい版 1.1 があります（今は 1.0）")   # winget の分は出す
        self.until(w, lambda: self.note(w, "deno") == "自動で見つけました 1.0")   # winget 以外は、古い記録があっても出さない
        self.assertIn("winget で更新", self.buttons(w))
        self.assertEqual(w.app_note["text"].strip(), "ytdlp Server: 1.0")
        w.check.set(True)
        w.auto.set(True)
        w.save()
        saved = self.c.read_for_edit(self.file)
        self.assertEqual((saved["check_updates"], saved["auto_update"]), (True, True))

    def test_tabs_are_large_and_can_be_pressed_anywhere(self) -> None:
        w = self.open()
        area = [(x, y) for x in range(0, w.root.winfo_width(), 2) for y in range(w.px(60)) if w.book.identify(x, y)]
        for tab in (1, 0):
            mine = [(x, y) for x, y in area if str(w.root.tk.call(w.book, "index", f"@{x},{y}")) == str(tab)]   # 端では、番号が返らないことがある
            top, bottom = min(y for _, y in mine), max(y for _, y in mine)
            self.assertGreaterEqual(bottom - top + 1, w.px(30))
            w.book.event_generate("<Button-1>", x=min(x for x, _ in mine) + w.px(6), y=top + w.px(5))   # 文字の周りの余白
            w.root.update()
            self.assertEqual(w.book.index("current"), tab)

    def test_broken_file_opens_with_defaults(self) -> None:
        self.file.write_text("port = \n", encoding="utf-8")
        self.assertEqual(self.open().values(), self.c.DEFAULTS)

    def test_ssl_is_chosen_here_and_the_certificate_screen_needs_it_saved(self) -> None:
        self.tool("yt-dlp", "ffmpeg", "deno")
        opened = []
        w = self.open(open_certificate=lambda: opened.append(True))
        self.assertTrue(w.certificate.instate(["disabled"]))
        w.ssl.set(True)
        w.root.update()
        self.assertTrue(w.certificate.instate(["disabled"]), "保存して動かすまでは開けない")
        w.save()
        self.assertIs(self.c.read_for_edit(self.file)["ssl"], True)

        w = self.open(open_certificate=lambda: opened.append(True), address=lambda: "https://192.168.1.23:8443/")
        self.until(w, w.address.winfo_ismapped)
        self.shot(w, "1-basic-ssl")
        w.certificate.invoke()
        self.assertEqual(opened, [True])
        w.ssl.set(False)
        w.root.update()
        self.assertTrue(w.certificate.instate(["disabled"]))

    def test_ssl_problem_is_shown_beside_the_ssl_port_while_ssl_is_on(self) -> None:
        self.tool("yt-dlp", "ffmpeg", "deno")
        self.file.write_text("ssl = true\n", encoding="utf-8")
        w = self.open(ssl_problem="8443 番は使えません")
        self.assertEqual((w.book.select(), self.note(w, "ssl_port")), (str(w.advanced), "8443 番は使えません"))
        self.assertTrue(w.certificate.instate(["disabled"]))
        w.vars["ssl_port"].set(w.vars["port"].get())
        self.assertIn("別の番号", self.note(w, "ssl_port"))
        w.ssl.set(False)
        w.root.update()
        self.assertNotIn("使えません", self.note(w, "ssl_port"))


class SslWindowsTest(unittest.TestCase):
    """初回のダイアログと、証明書を入れる画面 (ssl_windows.py)。"""

    setUp = SettingsWindowTest.setUp
    alive = staticmethod(SettingsWindowTest.alive)
    shot = SettingsWindowTest.shot
    all = SettingsWindowTest.all

    def build(self, make: object) -> object:
        root = tk.Tk()
        self.addCleanup(lambda: self.alive(root) and root.destroy())
        window = make(root, __import__("ssl_windows"))
        root.update()
        return window

    def welcome(self) -> object:
        self.c.create_template(self.file)
        return self.build(lambda root, s: s.Welcome(root, self.file))

    def test_welcome_chooses_nothing_by_itself(self) -> None:
        w = self.welcome()
        self.assertEqual([str(b["text"]) for b in w.buttons], ["SSL を有効にする", "SSL なしで続ける"])
        self.assertEqual({str(b.cget("style")) for b in w.buttons}, {""}, "同じ見た目で並べる")
        self.assertEqual(w.buttons[0].winfo_width(), w.buttons[1].winfo_width())
        self.assertNotIn(w.root.focus_get(), w.buttons)
        w.root.event_generate("<Return>")
        w.root.update()
        self.assertTrue(self.alive(w.root), "Enter では何も起きない")
        self.shot(w, "welcome")
        w.buttons[1].invoke()
        self.assertFalse(self.alive(w.root))
        self.assertIs(self.c.read_for_edit(self.file)["ssl"], False)

    def test_welcome_can_enable_ssl(self) -> None:
        w = self.welcome()
        w.buttons[0].invoke()
        self.assertFalse(self.alive(w.root))
        self.assertIs(self.c.read_for_edit(self.file)["ssl"], True)
        self.assertEqual(w.problem, "")

    def test_certificate_screen_tells_when_a_phone_connected(self) -> None:
        connected, stopped, opened = self.app / "ssl-connected", [], []
        connected.touch()
        os.utime(connected, (0, 0))   # 前につながったときの印は、数えない
        url = "http://192.168.1.10:8080/setup.html"
        w = self.build(lambda root, s: s.Certificate(root, url, connected, stop=lambda: stopped.append(True),
                                                     open_link=opened.append))
        s = __import__("ssl_windows")
        w.poll()
        self.assertEqual(w.status["text"], s.WAITING)
        self.assertTrue(w.qr.find_all())
        self.shot(w, "certificate")
        w.link.event_generate("<Button-1>")
        self.assertEqual(opened, [url])
        connected.touch()
        os.utime(connected, (time.time() + 1, time.time() + 1))
        w.poll()
        self.assertEqual(w.status["text"], s.CONNECTED)
        w.buttons[0].invoke()
        self.assertEqual((stopped, self.alive(w.root)), ([True], False))


if __name__ == "__main__":
    unittest.main()
