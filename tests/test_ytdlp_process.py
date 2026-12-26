"""yt-dlp の起動 (common/ytdlp_process.py) の単体テスト。"""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from helpers import load_service

MWEB = ["--extractor-args", "youtube:player_client=default,mweb"]


class YtdlpProcessTest(unittest.TestCase):
    def setUp(self) -> None:
        self.api = load_service("api", tempfile.mkdtemp())
        self.p = sys.modules["ytdlp_process"]

    def windows(self, **env: str) -> None:
        for patch in (mock.patch.object(self.p, "WINDOWS", True), mock.patch.object(self.p, "AUTO_UPDATE", False),
                      mock.patch.dict(os.environ, {"YTDLP_PATH": r"C:\Tools\yt-dlp.exe", **env})):
            patch.start()
            self.addCleanup(patch.stop)

    @unittest.skipIf(os.name == "nt", "Docker 版の動作")
    def test_docker_command_is_unchanged(self) -> None:
        with mock.patch("ytdlp_process.run", return_value="") as run:
            self.api.probe.probe_and_build_jobs("https://x/1", ["-f", "b"], None, None)
        self.assertEqual(run.call_args.args[0], [
            "yt-dlp", "-j", "--no-progress", "--flat-playlist", "--no-playlist", "-f", "b", *MWEB, "https://x/1"])
        load_service("worker", tempfile.mkdtemp())
        download = __import__("download")
        root = tempfile.mkdtemp()
        with mock.patch.object(download, "SAVEDIR", root), mock.patch("subprocess.Popen") as popen:
            popen.return_value.communicate.return_value = ("", "")
            download.run_yt_dlp({"id": "i", "url": "https://x/1", "options": ["-f", "b"], "filename": "f"})
        self.assertEqual(popen.call_args.args[0], [
            "yt-dlp", "--no-progress", "-f", "b", *MWEB, "-o", f"{root}/f.%(ext)s", "--no-playlist", "https://x/1"])
        self.assertEqual(popen.call_args.kwargs, {
            "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "text": True})

    def test_windows_command(self) -> None:
        self.windows(FFMPEG_PATH=r"C:\Tools\ffmpeg", DENO_PATH=r"C:\Tools\deno.exe")
        self.assertEqual(self.p.command(["-j"], ["-f", "b"], ["u"]), [
            r"C:\Tools\yt-dlp.exe", "--ignore-config", "--encoding", "utf-8",
            "--ffmpeg-location", r"C:\Tools\ffmpeg", "--js-runtimes", r"deno:C:\Tools\deno.exe",
            "-j", "-f", "b", "u"])

    def test_windows_command_without_optional_tools(self) -> None:
        self.windows(FFMPEG_PATH="", DENO_PATH="")
        self.assertEqual(self.p.command([], [], ["u"]), [
            r"C:\Tools\yt-dlp.exe", "--ignore-config", "--encoding", "utf-8", "u"])

    def test_windows_output_is_read_as_utf8(self) -> None:
        self.windows()
        with mock.patch("subprocess.Popen") as popen:
            self.p.start(["x"])
        kw = popen.call_args.kwargs
        self.assertEqual((kw["encoding"], kw["errors"], kw["creationflags"]), ("utf-8", "replace", 0x08000000))

    def test_run_returns_output_or_raises_with_reason(self) -> None:
        script = "import sys; print('out'); print('why', file=sys.stderr); sys.exit(int(sys.argv[1]))"
        self.assertEqual(self.p.run([sys.executable, "-c", script, "0"]), "out\n")
        with self.assertRaises(subprocess.CalledProcessError) as failed:
            self.p.run([sys.executable, "-c", script, "3"])
        self.assertEqual((failed.exception.returncode, failed.exception.stderr), (3, "why\n"))

    def test_windows_does_not_mention_updates(self) -> None:
        self.windows()
        client = self.api.app.test_client()
        with mock.patch.object(self.api.probe, "probe_and_build_jobs", side_effect=RuntimeError("boom")):
            r = client.post("/download", json={"url": "https://x/1"})
        self.assertEqual((r.status_code, r.json), (400, {"message": "yt-dlp probe failed."}))
        self.assertEqual(self.api.redis_client.published, [])


if __name__ == "__main__":
    unittest.main()
