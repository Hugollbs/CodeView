import sys
import tempfile
import time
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

    def test_output_does_not_overwrite_a_foreign_file(self):
        with tempfile.TemporaryDirectory() as root:
            notes = Path(root) / "notes.txt"
            notes.write_text("precious", encoding="utf-8")
            with self.assertRaises(SystemExit):
                scan.main([root, "-o", str(notes)])
            self.assertEqual(notes.read_text(encoding="utf-8"), "precious")
            output = str(Path(root) / "scan.json")
            scan.main([root, "-o", output])
            scan.main([root, "-o", output])


class DependenciesTest(unittest.TestCase):
    def links(self, files):
        with tempfile.TemporaryDirectory() as root:
            make_project(root, files)
            result = scan.scan(root)
        return [(d["from"], d["to"]) for d in result["dependencies"]], result["warnings"]

    def test_absolute_relative_and_sibling_imports(self):
        links, warnings = self.links({
            "main.py": "import os\nfrom pkg import core\n",
            "pkg/__init__.py": "",
            "pkg/core.py": "from .util import f\n",
            "pkg/util.py": "def f(): pass\n",
            "scripts/run.py": "import helper\n",
            "scripts/helper.py": "",
        })
        self.assertEqual(links, [
            ("main.py", "pkg/core.py"),
            ("pkg/core.py", "pkg/util.py"),
            ("scripts/run.py", "scripts/helper.py"),
        ])
        self.assertEqual(warnings, [])

    def test_subproject_root_and_standard_library(self):
        links, _ = self.links({
            "backend/app/__init__.py": "",
            "backend/app/db.py": "",
            "backend/tests/t.py": "from app import db\n",
            "pkg/__init__.py": "",
            "pkg/a.py": "import logging\n",
            "pkg/logging.py": "",
        })
        self.assertEqual(links, [("backend/tests/t.py", "backend/app/db.py")])

    def test_ignored_folders_and_generated_pages_are_not_silent(self):
        with tempfile.TemporaryDirectory() as root:
            make_project(root, {"out/a.py": "", "architecture.html": scan.PAGE_HEADER})
            result = scan.scan(root)
        self.assertEqual(result["file_count"], 0)
        self.assertEqual(result["warnings"], ["Dossier ignoré : out"])

    def test_links_in_other_languages(self):
        links, _ = self.links({
            "web/index.html": '<script src="app.js"></script>',
            "web/app.js": "import { x } from './lib/x.js'\n// import './old.js'\n",
            "web/lib/x.ts": "", "web/old.js": "",
            "mac/View.swift": 'let m = Model() // Other\n',
            "mac/Model.swift": "struct Model {}\n", "mac/Other.swift": "struct Other {}\n",
            "go.mod": "module ex.com/app\n",
            "cmd/main.go": 'import "ex.com/app/db"\nvar x = db.Open()\n',
            "db/open.go": "func Open() {}\n", "db/close.go": "func Close() {}\n",
            "sys/main.nix": "imports = [ ./disk.nix ];\n", "sys/disk.nix": "",
        })
        self.assertEqual(links, [
            ("cmd/main.go", "db/open.go"),
            ("mac/View.swift", "mac/Model.swift"),
            ("sys/main.nix", "sys/disk.nix"),
            ("web/app.js", "web/lib/x.ts"),
            ("web/index.html", "web/app.js"),
        ])

    def test_type_declared_twice_gives_no_link(self):
        links, _ = self.links({"A.swift": "struct T {}", "B.swift": "struct T {}", "C.swift": "T()"})
        self.assertEqual(links, [])

    def test_kotlin_extension_does_not_declare_the_type(self):
        links, _ = self.links({
            "Rules.kt": "fun late(t: Instant) = true",
            "Labels.kt": "fun Instant.label() = 1\nfun Badge() {}",
            "Screen.kt": "fun show() { Badge() }",
        })
        self.assertEqual(links, [("Screen.kt", "Labels.kt")])

    def test_nested_and_library_names_are_not_project_types(self):
        links, _ = self.links({
            "Net.swift": "final class Net {\n  enum State {}\n}\nstruct Binding {}",
            "View.swift": "struct V { @State var a = 1; @Binding var b: Int; let n = Net() }",
            "a/User.kt": "package a\ndata class User(val n: Int)",
            "b/Other.kt": "package b\nimport com.lib.User\nval u = User()",
            "b/Mine.kt": "package b\nimport a.User\nval u = User()",
        })
        self.assertEqual(links, [("View.swift", "Net.swift"), ("b/Mine.kt", "a/User.kt")])

    def test_html_addresses(self):
        links, _ = self.links({
            "docs/index.html": '<link href="/style.css"><script src="app.js?v=2"></script>'
                               '<!-- <script src="old.js"></script> --><a href="help/">',
            "style.css": "", "docs/style.css": "", "docs/app.js": "", "docs/old.js": "",
            "docs/help/index.html": "", "docs/help/index.js": "",
        })
        self.assertEqual([target for _, target in links], ["docs/app.js", "docs/help/index.html", "style.css"])

    def test_header_search_stays_fast_on_a_huge_comment(self):
        start = time.perf_counter()
        scan.header_comment("let x = 1\n" + "/// a\n" * 50_000)
        self.assertLess(time.perf_counter() - start, 2)

    def test_header_comment(self):
        cases = {
            "//\n//  V.swift\n//  App\n//\n//  Created by A on 1/1/26.\n//\nimport UI\n/// L'écran.\nstruct V {}": "L'écran.",
            '# -*- coding: utf-8 -*-\n"""Vrai texte."""': "Vrai texte.",
            '# Copyright 2026\n\n"""Compte les pages."""': "Compte les pages.",
            "//go:build linux\n\n// Package a counts.\npackage a": "Package a counts.",
            "# import os\n# x = 1\n": None,
            '#!/usr/bin/env python3\n"""Lance le jeu.\n\nDétails."""\n': "Lance le jeu.",
            "// Dessine la carte\n// du monde.\nlet x = 1": "Dessine la carte du monde.",
            "/* Copyright 2026 */": None,
            "import UI\n\n/// Le panneau.\n@MainActor\nstruct P {}": "Le panneau.",
            "package a\n/**\n * Un agent.\n */\ndata class Agent(val n: Int)": "Un agent.",
            "let x = 1 // non": None,
            "": None,
        }
        for text, expected in cases.items():
            self.assertEqual(scan.header_comment(text), expected, text)

    def test_syntax_error_is_reported_not_fatal(self):
        links, warnings = self.links({"bad.py": "def (:\n"})
        self.assertEqual(links, [])
        self.assertEqual(len(warnings), 1)


if __name__ == "__main__":
    unittest.main()
