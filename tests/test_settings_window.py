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
        self.c, self.w = __import__("app_config"), __import__("settings_window")
        self.app = Path(tempfile.mkdtemp(prefix="設定 "))
        self.file = self.app / "config.toml"
        patch = mock.patch.dict(os.environ, {"PATH": ""})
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
        self.assertEqual(w.message["text"], "yt-dlp.exe を指定してください")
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
        self.assertEqual(w.book.select(), str(w.basic))
        self.assertEqual(self.note(w, "deno"), "ファイルがありません")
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
        self.assertEqual((w.vars["yt_dlp"].get(), self.note(w, "yt_dlp")), (chosen, "指定した場所を使います"))
        with mock.patch.object(self.w.filedialog, "askdirectory", return_value=""):
            w.browse("download_dir", folder=True)
        self.assertEqual(w.vars["download_dir"].get(), "", "取り消したら変えない")
        for link in [c for c in self.all(w.basic) if str(c.cget("style") if "style" in c.keys() else "") == "Link.TLabel"]:
            link.event_generate("<Button-1>")
        self.assertEqual(self.opened, [t.url for t in self.w.TOOLS])

    def until(self, window: object, condition: object) -> None:
        end = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), end, [self.note(window, t.key) for t in self.w.TOOLS])
            window.root.update()
            time.sleep(0.02)

    def test_updates_are_shown_and_ytdlp_can_be_updated(self) -> None:
        self.tool("yt-dlp", "ffmpeg", "deno")
        have = {"yt_dlp": "2026.10.26", "ffmpeg": "", "deno": "2.9.10"}
        go, asked = threading.Event(), []

        def update(path: str) -> str:
            asked.append(path)
            go.wait(10)
            have["yt_dlp"] = "2026.12.12"
            return ""
        u = self.w.update_check
        with mock.patch.object(u, "installed", lambda key, _: have[key]), mock.patch.object(u, "in_use") as used, \
                mock.patch.object(u, "update_ytdlp", update):
            used.return_value = True
            w = self.open(latest={"yt_dlp": "2026.12.12", "ffmpeg": "9.1", "deno": "2.9.10", "app": "1.4"}, version="1.3")
            size = w.root.geometry()
            self.until(w, lambda: "使用中" in self.note(w, "yt_dlp"))
            self.assertTrue(w.update_button.instate(["disabled"]))
            self.shot(w, "6-in-use")
            used.return_value = False
            self.until(w, lambda: w.update_button.instate(["!disabled"]))
            self.assertEqual(self.note(w, "yt_dlp"), "新しい版 2026.12.12 があります（今は 2026.10.26）")
            self.assertEqual(self.note(w, "deno"), "自動で見つけました（2.9.10）")
            self.assertIn("確認できません", self.note(w, "ffmpeg"))
            self.assertIn("新しい版 1.4 があります（今は 1.3）", w.app_note["text"])
            self.shot(w, "5-update")
            w.update_button.invoke()
            self.assertEqual(self.note(w, "yt_dlp"), "更新しています…")
            self.assertTrue(w.update_button.instate(["disabled"]))
            go.set()
            self.until(w, lambda: self.note(w, "yt_dlp") == "自動で見つけました（2026.12.12）")
            self.assertFalse(w.update_button.winfo_ismapped())
            self.assertEqual((asked, w.root.geometry()), ([str(self.app / f"yt-dlp{EXE}")], size))
            w.book.select(w.advanced)
            self.shot(w, "7-advanced-update")

    def test_reason_is_shown_when_the_update_fails(self) -> None:
        self.tool("yt-dlp")
        u = self.w.update_check
        with mock.patch.object(u, "installed", return_value="1.0"), mock.patch.object(u, "in_use", return_value=False), \
                mock.patch.object(u, "update_ytdlp", return_value="Unable to write"):
            w = self.open(latest={"yt_dlp": "1.1"})
            self.until(w, lambda: self.can_press(w))
            w.update_button.invoke()
            self.until(w, lambda: w.message["text"] == "yt-dlp を更新できませんでした: Unable to write" and self.can_press(w))

    @staticmethod
    def can_press(window: object) -> bool:
        return bool(window.update_button.winfo_ismapped()) and window.update_button.instate(["!disabled"])

    def test_nothing_is_told_when_the_check_is_off(self) -> None:
        self.tool("yt-dlp", "ffmpeg", "deno")
        self.file.write_text("check_updates = false\n", encoding="utf-8")
        with mock.patch.object(self.w.update_check, "installed", return_value="1.0"):
            w = self.open(latest={"yt_dlp": "1.1"})
            self.until(w, lambda: self.note(w, "yt_dlp") == "自動で見つけました（1.0）")
            self.assertFalse(w.update_button.winfo_ismapped())
        w.check.set(True)
        w.save()
        self.assertTrue(self.c.read_for_edit(self.file)["check_updates"])

    def test_broken_file_opens_with_defaults(self) -> None:
        self.file.write_text("port = \n", encoding="utf-8")
        self.assertEqual(self.open().values(), self.c.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
