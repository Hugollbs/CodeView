import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import git_exclude  # noqa: E402


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout


# Les réglages git de la machine ne doivent pas changer le résultat des tests.
@mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
class GitExcludeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def page(self, name="architecture.html"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("page", encoding="utf-8")
        return path

    def test_page_is_ignored_and_project_files_are_untouched(self):
        git(self.root, "init", "-q")
        page = self.page("docs/a [1].html")
        (self.root / ".git/info/exclude").write_text("*.log", encoding="utf-8")
        self.assertIn("ignoré", git_exclude.exclude_from_git(page))
        self.assertEqual(git(self.root, "status", "--porcelain"), "")
        self.assertFalse((self.root / ".gitignore").exists())
        rules = (self.root / ".git/info/exclude").read_text(encoding="utf-8")
        self.assertTrue(rules.startswith("*.log\n"))
        self.assertIsNone(git_exclude.exclude_from_git(page))
        self.assertEqual((self.root / ".git/info/exclude").read_text(encoding="utf-8"), rules)

    def test_tracked_page_is_reported_not_removed(self):
        git(self.root, "init", "-q")
        page = self.page()
        git(self.root, "add", "architecture.html")
        self.assertIn("déjà suivi", git_exclude.exclude_from_git(page))
        self.assertEqual(git(self.root, "ls-files"), "architecture.html\n")

    def test_outside_a_repository_nothing_happens(self):
        self.assertIsNone(git_exclude.exclude_from_git(self.page()))


if __name__ == "__main__":
    unittest.main()
