"""設定画面 (settings_window.py)。画面を出せる環境だけで動く。

SCREENSHOTS にフォルダを渡すと、画面の写しを置く。
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

SRC = str(ROOT / "services/windows/src")
SHOTS = os.environ.get("SCREENSHOTS", "")
EXE = ".exe" if os.name == "nt" else ""
try:
    import tkinter as tk
    tk.Tk().destroy()
except (ImportError, RuntimeError, Exception) as e:  # noqa: BLE001 (部品が無いか、画面が無い)
    raise unittest.SkipTest(f"画面を出せない: {e}") from e


class SettingsWindowTest(unittest.TestCase):
    def setUp(self) -> None:
        sys.path.insert(0, SRC)
        self.addCleanup(sys.path.remove, SRC)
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

    def open(self, **options: str) -> object:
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

    def test_broken_file_opens_with_defaults(self) -> None:
        self.file.write_text("port = \n", encoding="utf-8")
        self.assertEqual(self.open().values(), self.c.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
