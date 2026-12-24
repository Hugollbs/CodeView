import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import scan  # noqa: E402


def make_project(root, files):
    for name, content in files.items():
        path = Path(root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


class ScanTreeTest(unittest.TestCase):
    def test_tree_skips_hidden_and_dependency_folders(self):
        with tempfile.TemporaryDirectory() as root:
            make_project(root, {
                "src/app.py": "a = 1\nb = 2\n",
                "README.md": "# x\n",
                ".env": "SECRET=1\n",
                "node_modules/lib.js": "x\n",
            })
            result = scan.scan(root)
        self.assertEqual([n["name"] for n in result["tree"]], ["src", "README.md"])
        self.assertEqual(result["file_count"], 2)
        self.assertEqual(result["tree"][0]["children"][0]["lines"], 2)
        self.assertEqual(result["languages"], {"Python": 1, "Markdown": 1})

    def test_empty_project(self):
        with tempfile.TemporaryDirectory() as root:
            result = scan.scan(root)
        self.assertEqual(result["tree"], [])
        self.assertEqual(result["file_count"], 0)

    def test_missing_folder_is_an_error(self):
        with self.assertRaises(NotADirectoryError):
            scan.scan("/nonexistent/codeview")

    def test_binary_file_has_no_line_count(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "data.bin").write_bytes(b"\0\1\2")
            result = scan.scan(root)
        self.assertIsNone(result["tree"][0]["lines"])


if __name__ == "__main__":
    unittest.main()
