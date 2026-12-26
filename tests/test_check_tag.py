"""Release を作ってよいタグの判定 (services/windows/tools/check_tag.py)。"""
import subprocess
import sys
import tempfile
import unittest

from helpers import ROOT

sys.path.insert(0, str(ROOT / "services/windows/tools"))
import check_tag  # noqa: E402


class CheckTagTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = tempfile.mkdtemp()
        self.git("init", "-q", "-b", "main")
        self.commit("first")
        self.git("tag", "v1")
        self.git("checkout", "-q", "-b", "feature")
        self.commit("work")
        self.git("tag", "v-merged-side")
        self.git("checkout", "-q", "main")
        self.commit("second")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "feature")
        self.git("tag", "-a", "v2", "-m", "注釈付き")
        self.git("checkout", "-q", "-b", "other")
        self.commit("not merged")
        self.git("tag", "v-other")
        self.git("branch", "v-other", "main")   # 同じ名前のブランチと取り違えない

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                        "-c", "tag.gpgsign=false", *args], cwd=self.repo, check=True, capture_output=True)

    def commit(self, message: str) -> None:
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def test_only_main_line(self) -> None:
        for tag, ok in (("v1", True), ("v2", True), ("v-merged-side", False), ("v-other", False)):
            with self.subTest(tag=tag):
                self.assertEqual(check_tag.on_main_line(tag, "main", self.repo), ok)

    def test_unknown_tag_is_an_error(self) -> None:
        with self.assertRaises(subprocess.CalledProcessError):
            check_tag.on_main_line("none", "main", self.repo)


if __name__ == "__main__":
    unittest.main()
