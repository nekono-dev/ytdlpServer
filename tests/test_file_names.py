"""Windows で使える名前に直す処理 (common/file_names.py) の単体テスト。"""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from helpers import FakeRedis, load_service


class NamesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.api = load_service("api", tempfile.mkdtemp())
        self.n = sys.modules["file_names"]

    def windows(self, on: bool = True) -> None:  # noqa: FBT001, FBT002
        patch = mock.patch.object(self.n, "WINDOWS", on)
        patch.start()
        self.addCleanup(patch.stop)

    def test_reserved_names(self) -> None:
        self.windows()
        for name in ("CON", "nul", "Com1", "LPT9", "COM¹", "CON.mp4", "aux .x", "CONIN$", " CON"):
            with self.subTest(name=name):
                self.assertEqual(self.n.folder_name(name), "_" + name.strip())
                self.assertEqual(self.n.file_name(r"C:\v", name), "_" + name.strip())
        for name in ("CONSOLE", "COM", "COM10", "a.CON", "題名"):
            with self.subTest(name=name):
                self.assertEqual(self.n.folder_name(name), name)

    def test_trailing_dots_spaces_and_controls(self) -> None:
        self.windows()
        self.assertEqual([self.n.folder_name(x) for x in ("a. .", "...", ". .", "a\x01b", "", "a..b")],
                         ["a", "", "", "a_b", "", "a..b"])

    def test_length(self) -> None:
        self.windows()
        folder = "C:\\" + "f" * 97          # 100 文字
        name = self.n.file_name(folder, "あ" * 300)
        self.assertEqual(len(name), 259 - 101 - 55)
        self.assertEqual(self.n.file_name("C:\\v", "題名"), "題名")
        emoji = self.n.file_name(folder, "a" + "😀" * 300)   # 1 つで 2 文字と数える
        self.assertEqual((len(emoji), len(emoji.encode("utf-16-le")) // 2), (52, 103))
        self.assertEqual(self.n.file_name(folder, "a" + "😀" * 51 + "x" * 9)[-1], "😀", "絵文字の途中で切らない")
        self.assertEqual(len(self.n.folder_name("あ" * 300)), 100)
        with self.assertRaises(self.n.NameTooLongError):
            self.n.file_name("C:\\" + "f" * 200, "a")

    def test_case_is_ignored_when_reserving(self) -> None:
        self.windows()
        self.assertEqual(self.n.identity(r"C:\V\Title"), self.n.identity(r"c:\v\TITLE"))

    def test_linux_is_unchanged(self) -> None:
        self.windows(False)
        for name in ("CON", "a. ", "...", "x" * 500, "a\x01"):
            self.assertEqual((self.n.folder_name(name), self.n.file_name("/v", name)), (name, name))
        self.assertEqual(self.n.identity("/V/a"), "/V/a")

    def test_api_savedir(self) -> None:
        client = self.api.app.test_client()

        def post(savedir: str) -> tuple[int, dict]:
            r = client.post("/schedule", json={"url": "https://x/1", "savedir": savedir})
            return r.status_code, r.json
        self.windows(False)
        self.assertEqual(post("...")[0], 200)
        self.windows()
        self.assertEqual((post("...")[0], post(". .")[0], post("CON")[0], post("")[0]), (400, 400, 200, 200))
        saved = [json.loads(x)["savedir"] for x in self.api.redis_client.lists["ytdlp:requests"]]
        self.assertEqual(saved, ["...", "_CON", ""])

    def test_worker_uses_fixed_names(self) -> None:
        store = FakeRedis()
        worker = load_service("worker", tempfile.mkdtemp(), store)
        self.n = sys.modules["file_names"]
        self.windows()
        root = Path(tempfile.mkdtemp())
        sys.modules["download"].SAVEDIR = root
        store.rpush("ytdlp:queue", '{"id": "a", "url": "u", "options": [], "filename": "NUL"}',
                    '{"id": "b", "url": "u", "options": [], "filename": "Title."}',
                    '{"id": "c", "url": "u", "options": [], "filename": "title"}')
        with mock.patch.object(worker, "run_yt_dlp", return_value=(True, "")):
            for _ in range(3):
                worker.run("w", threading.Event())
        self.assertEqual([store.hget(f"ytdlp:jobs:completed:{i}", "output_name") for i in "abc"],
                         ["_NUL", "Title", "title (1)"])
        with mock.patch.object(self.n, "MAX_PATH", 60):
            store.rpush("ytdlp:queue", '{"id": "d", "url": "u", "options": [], "filename": "x"}')
            self.assertEqual(worker.run("w", threading.Event()), 0)
        self.assertIn("長すぎます", store.hget("ytdlp:jobs:failed:d", "error"))


class ReplaceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.c = load_service("api", str(self.dir)).cookies
        self.files = sys.modules["files"]

    def test_replaced_while_other_side_reads(self) -> None:
        """相手が開いている間に保存しても、閉じるのを待って置き換える (Windows では、待たないと失敗する)。"""
        path = self.c.save_profile("a", b"old")
        reader = path.open("rb")
        threading.Timer(0.5, reader.close).start()
        self.c.save_profile("a", b"new\n")
        self.assertEqual(path.read_bytes(), b"new\n")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["a.txt"])

    def test_gives_up_after_a_while(self) -> None:
        source = mock.Mock()
        source.replace.side_effect = [PermissionError, PermissionError, None]
        with mock.patch.object(self.files.os, "name", "nt"):
            self.files.replace(source, "dst")
        self.assertEqual(source.replace.call_count, 3)
        source.replace.side_effect = PermissionError
        with mock.patch.object(self.files.os, "name", "nt"), mock.patch.object(self.files, "RETRY_SECONDS", 0.1), \
                self.assertRaises(PermissionError):
            self.files.replace(source, "dst")
        source.replace.reset_mock()
        with mock.patch.object(self.files.os, "name", "posix"), self.assertRaises(PermissionError):
            self.files.replace(source, "dst")
        source.replace.assert_called_once()


if __name__ == "__main__":
    unittest.main()
