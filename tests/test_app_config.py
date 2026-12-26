"""Windows 版の設定ファイル (app_config.py)、ログ (log_file.py)。"""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT

SRC = str(ROOT / "services/windows/src")
EXE = ".exe" if os.name == "nt" else ""


class Case(unittest.TestCase):
    def setUp(self) -> None:
        sys.path.insert(0, SRC)
        self.addCleanup(sys.path.remove, SRC)
        self.tmp = Path(tempfile.mkdtemp(prefix="設定 "))


class ConfigTest(Case):
    def setUp(self) -> None:
        super().setUp()
        self.c = __import__("app_config")
        self.file = self.tmp / "config.toml"
        self.exe = self.tmp / "指定した yt-dlp.exe"
        self.exe.write_text("")
        self.base = f"yt_dlp = '{self.exe}'\ndownload_dir = '{self.tmp / '保存先'}'\n"

    def load(self, extra: str = "", encoding: str = "utf-8", base: str | None = None) -> object:
        self.file.write_bytes(((self.base if base is None else base) + extra).encode(encoding))
        with mock.patch.dict(os.environ, {"PATH": "", "LOCALAPPDATA": "", "ProgramFiles": ""}):
            return self.c.load(self.file)

    def tool(self, folder: Path, name: str) -> str:
        folder.mkdir(exist_ok=True)
        path = folder / (f"{name}.exe" if os.name == "nt" else name)
        path.write_text("")
        return str(path)

    def problems(self, extra: str = "", **options: str) -> str:
        with self.assertRaises(self.c.ConfigError) as e:
            self.load(extra, **options)
        return str(e.exception)

    def test_template_is_created_once_and_works_when_ytdlp_is_beside_the_app(self) -> None:
        self.assertTrue(self.c.create_template(self.file))
        text = self.file.read_text(encoding="utf-8")
        self.assertRegex(self.problems(text, base=""), r"^yt_dlp: yt-dlp\.exe が見つかりません[^\n]*$")
        beside = self.tool(self.tmp, "yt-dlp")
        config = self.load(text, base="")
        self.assertEqual((config.yt_dlp, config.download_dir), (beside, str(self.tmp / "download")))
        self.assertTrue((self.tmp / "download").is_dir())
        self.assertEqual((config.port, config.max_downloads, config.retry_count, config.allowed_hosts), (8080, 1, 5, ()))
        self.file.write_text("mine", encoding="utf-8")
        self.assertFalse(self.c.create_template(self.file))
        self.assertEqual(self.file.read_text(encoding="utf-8"), "mine", "書いた設定を上書きしない")

    def test_bom_crlf_and_japanese_paths(self) -> None:
        self.base = self.base.replace("\n", "\r\n")
        config = self.load(encoding="utf-8-sig")
        self.assertEqual(config.yt_dlp, str(self.exe))
        self.assertEqual(config.download_dir, str(self.tmp / "保存先"), "無くても、後からつながることがある")
        self.assertFalse((self.tmp / "download").exists(), "指定があれば作らない")

    def test_all_problems_are_shown_with_names(self) -> None:
        missing = self.tmp / "無い.exe"
        found = self.problems(
            f"ffmpeg = '{missing}'\nbrowser = '{missing}'\nport = 0\nmax_downloads = true\nretry_count = '5'\n"
            "allowed_hosts = ['http://x']\ncheck_updates = 'no'\nauto_update = 1\ndowload = 1\n", base=f"yt_dlp = '{missing}'\n").split("\n")
        self.assertEqual({x.split(":")[0] for x in found}, {
            "yt_dlp", "ffmpeg", "browser", "port", "max_downloads", "retry_count", "allowed_hosts", "check_updates", "auto_update",
            "dowload"})
        self.assertIn(f"yt_dlp: ファイルがありません: {missing}", found)

    def test_paths_must_be_absolute_text(self) -> None:
        self.assertIn("yt_dlp: ", self.problems(base="yt_dlp = 'yt-dlp.exe'\ndownload_dir = 5\n"))
        self.assertIn("一重引用符", self.problems(base='yt_dlp = "C:\\Tools\\yt-dlp.exe"\n'), "\\T は読めない書き方")
        self.assertIn("一重引用符", self.problems(base='yt_dlp = "C:\\tools\\new.exe"\n'), "\\t と \\n は別の文字になる")

    @unittest.skipUnless(os.name == "nt", "Windows のパスの形")
    def test_windows_paths(self) -> None:
        for path, ok in ((r"D:\Videos", True), (r"\\nas\share", True), ("D:/Videos", True), (r"\Videos", False),
                         ("D:Videos", False)):
            with self.subTest(path=path):
                self.assertEqual(self.c._problem("download_dir", path) == "", ok)

    def test_broken_files(self) -> None:
        self.assertIn("UTF-8", self.problems("# 日本語", encoding="cp932", base=""))
        self.assertIn("line 1", self.problems(base="yt_dlp\n"))
        self.file.unlink()
        self.file.mkdir()
        with self.assertRaisesRegex(self.c.ConfigError, "開けません"):
            self.c.load(self.file)

    def test_tools_are_found_beside_the_app_then_in_path(self) -> None:
        first, second = self.tmp / "1", self.tmp / "2"
        in_path = {n: self.tool(second, n) for n in ("yt-dlp", "ffmpeg", "deno")}
        in_first = self.tool(first, "deno")
        beside = self.tool(self.tmp, "ffmpeg")
        self.file.write_text("", encoding="utf-8")
        path = os.pathsep.join(["", ".", str(first), str(second)])
        with mock.patch.dict(os.environ, {"PATH": path}):
            config = self.c.load(self.file)
            self.assertEqual((config.yt_dlp, config.ffmpeg, config.deno), (in_path["yt-dlp"], beside, in_first))
            self.tool(self.tmp, "yt-dlp")
            self.file.write_text(self.base, encoding="utf-8")
            self.assertEqual(self.c.load(self.file).yt_dlp, str(self.exe), "書いてあれば、それだけを使う")

    def test_winget_is_searched_between_the_app_folder_and_path(self) -> None:
        packages = self.tmp / "local/Microsoft/WinGet/Packages"
        old = packages / "Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0.3/bin"
        old.mkdir(parents=True)
        in_winget, in_path = self.tool(old, "ffmpeg"), self.tool(self.tmp / "2", "ffmpeg")
        self.tool(self.tmp, "yt-dlp")
        self.file.write_text("", encoding="utf-8")
        with mock.patch.dict(os.environ, {"PATH": str(Path(in_path).parent), "LOCALAPPDATA": str(self.tmp / "local"),
                                          "ProgramFiles": ""}):
            config = self.c.load(self.file)
            self.assertEqual(config.ffmpeg, in_winget)
            os.environ.update(self.c.environment(config, self.tmp))
            cmd = [config.yt_dlp, "--ffmpeg-location", in_winget, "u"]
            self.assertEqual(self.c.relocate(self.file, cmd), cmd)
            old.parent.rename(old.parents[1] / "ffmpeg-9.1")   # 更新で、フォルダの名前が変わる
            now = in_winget.replace("9.0.3", "9.1")
            self.assertEqual(self.c.relocate(self.file, cmd), [config.yt_dlp, "--ffmpeg-location", now, "u"])
            self.assertEqual(os.environ["FFMPEG_PATH"], now, "次からは初めから今の場所")
            self.assertEqual(self.c.relocate(self.file, ["winget", in_winget]), ["winget", in_winget])
            Path(self.tool(self.tmp, "ffmpeg"))
            self.assertEqual(self.c.load(self.file).ffmpeg, str(self.tmp / f"ffmpeg{EXE}"))

    def test_forget_tool_keeps_the_rest(self) -> None:
        self.file.write_text(f"# メモ\nyt_dlp = '{self.exe}'\nport = 81\n", encoding="utf-8")
        self.c.forget_tool(self.file, "yt_dlp")
        self.assertEqual(self.file.read_text(encoding="utf-8"), "# メモ\nyt_dlp = ''\nport = 81\n")
        before = self.file.stat().st_mtime_ns
        self.c.forget_tool(self.file, "deno")
        self.assertEqual(self.file.stat().st_mtime_ns, before)

    def test_missing_tools_are_listed(self) -> None:
        self.assertEqual(self.load().missing, ("ffmpeg.exe", "deno.exe"))
        self.tool(self.tmp, "deno")
        self.assertEqual(self.load().missing, ("ffmpeg.exe",))

    def saved(self, text: str, **changes: object) -> str:
        self.file.write_bytes(text.encode())
        values = {**self.c.read_for_edit(self.file), **changes}
        self.c.save(self.file, values)
        self.assertEqual(self.c.read_for_edit(self.file), values)
        return self.file.read_bytes().decode().replace("\r\n", "\n")

    def test_save_keeps_what_the_user_wrote(self) -> None:
        text = "# 自分のメモ\nport = 8080 # 既定\nretry_count = 3   # 少なめ\n"
        self.assertEqual(self.saved(text, port=8081, allowed_hosts=["a.example", "b"]),
                         "# 自分のメモ\nport = 8081\nretry_count = 3   # 少なめ\n\nallowed_hosts = ['a.example', 'b']\n")
        self.assertFalse((self.tmp / "config.toml.bak").exists())
        for path in (r"C:\Tools\new\yt-dlp.exe", r"\\nas\共有\動画", r"C:\it's\a.exe"):
            self.saved(self.c.TEMPLATE, yt_dlp=path)
        self.assertIn("\ncheck_updates = false\n", self.saved(self.c.TEMPLATE, check_updates=False))

    def test_save_rebuilds_files_it_cannot_edit(self) -> None:
        for text in ("port = \n", "dowload = 1\n", "allowed_hosts = [\n  'a',\n]\nport = 1\n"):
            with self.subTest(text=text):
                self.assertIn("# 画面を開くとき", self.saved(text, port=9000, allowed_hosts=[]))
                self.assertEqual((self.tmp / "config.toml.bak").read_text(), text)

    def test_save_creates_the_file_and_explains_failure(self) -> None:
        values = {**self.c.DEFAULTS, "port": 81}
        self.c.save(self.file, values)
        self.assertEqual(self.c.read_for_edit(self.file), values)
        with self.assertRaisesRegex(self.c.ConfigError, "書き込めません"):
            self.c.save(self.tmp / "無い" / "config.toml", values)

    def test_unwritable_app_folder_is_explained(self) -> None:
        with self.assertRaisesRegex(self.c.ConfigError, "書き込めるフォルダ"):
            self.c.create_template(self.tmp / "無い" / "config.toml")
        (self.tmp / "download").write_text("")
        self.assertRegex(self.problems(base=f"yt_dlp = '{self.exe}'\n"), "^download_dir: .*を作れません")

    def test_environment_overwrites_everything(self) -> None:
        """再起動では前の環境変数が引き継がれるため、空の項目も上書きする。"""
        env = self.c.environment(self.load("max_downloads = 3\nallowed_hosts = ['a.example']"), self.tmp)
        self.assertEqual((env["FFMPEG_PATH"], env["DENO_PATH"], env["BROWSER_PATH"]), ("", "", ""))
        self.assertEqual((env["WORKER_MAX"], env["RETRY_COUNT"]), ("3", "5"))
        self.assertTrue(all(isinstance(v, str) for v in env.values()))


class LogTest(Case):
    def setUp(self) -> None:
        super().setUp()
        self.l = __import__("log_file")

    def test_lines_have_time_and_old_files_are_removed(self) -> None:
        log = self.l.LogFile(self.tmp, max_bytes=1000, files=3)
        for i in range(200):
            print("行", i, file=log)
        files = sorted(self.tmp.iterdir())
        self.assertEqual([f.name for f in files], [self.l.FILE_NAME, f"{self.l.FILE_NAME}.1", f"{self.l.FILE_NAME}.2"])
        self.assertLessEqual(sum(f.stat().st_size for f in files), 3000)
        lines = files[0].read_text(encoding="utf-8").splitlines()
        self.assertRegex(lines[-1], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d 行 199$")

    def test_threads_do_not_mix_lines(self) -> None:
        log = self.l.LogFile(self.tmp)

        def work(n: int) -> None:
            for _ in range(50):
                print(n, n, n, file=log)
        threads = [threading.Thread(target=work, args=(n,)) for n in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        lines = log.path.read_text(encoding="utf-8").splitlines()
        self.assertEqual({x[20:] for x in lines}, {f"{n} {n} {n}" for n in range(5)})
        self.assertEqual(len(lines), 250)

    def test_unwritable_log_does_not_stop_the_app(self) -> None:
        log = self.l.LogFile(self.tmp)
        log.path.mkdir()
        print("x", file=log)


if __name__ == "__main__":
    unittest.main()
