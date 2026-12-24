import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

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
            with contextlib.redirect_stdout(io.StringIO()):
                scan.main([root, "-o", output])
                scan.main([root, "-o", output])


class ProjectFactsTest(unittest.TestCase):
    def scan(self, files, git=False):
        with tempfile.TemporaryDirectory() as folder:
            make_project(folder, files)
            if git:
                subprocess.run(["git", "init", "-q", folder], check=True)
            return scan.scan(folder)

    def files(self, result):
        return {node["path"]: node for node in scan.iter_files(result["tree"])}

    def test_git_ignored_files_are_left_out(self):
        files = {"a.py": "", "cache/x.py": "", "cache/y.py": "", "local.json": "{}"}
        rules = {".gitignore": "cache/\nlocal.json\n"}
        result = self.scan({**files, **rules}, git=True)
        self.assertEqual([node["path"] for node in result["tree"]], ["a.py"])
        self.assertIn("Fichiers ignorés par git, non montrés : 3", result["warnings"])
        self.assertEqual(len(self.files(self.scan({**files, **rules}))), 4)
        # Un projet entièrement ignoré par un dépôt plus grand reste analysable.
        self.assertEqual(len(self.files(self.scan({**files, ".gitignore": "*\n"}, git=True))), 4)

    def test_submodule_keeps_the_ignore_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            root, library = Path(folder) / "p", Path(folder) / "lib"
            make_project(library, {"l.py": ""})
            make_project(root, {".gitignore": "cache/\n", "a.py": "", "cache/z.py": ""})
            def git(where, *args):
                subprocess.run(["git", "-C", str(where), "-c", "protocol.file.allow=always", "-c", "user.name=t",
                                "-c", "user.email=t@example.com", *args], check=True, capture_output=True)
            for where in (library, root):
                git(where, "init", "-q")
            git(library, "add", ".")
            git(library, "commit", "-qm", "x")
            for name in ("one", "two"):
                git(root, "submodule", "add", str(library), name)
            result = scan.scan(root)
        self.assertEqual(sorted(self.files(result)), ["a.py", "one/l.py", "two/l.py"])
        self.assertEqual(result["warnings"], ["Fichiers ignorés par git, non montrés : 1"])

    def test_repositories_in_a_plain_folder_use_their_own_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            make_project(folder, {"r/.gitignore": "x.py\n", "r/x.py": "", "r/a.py": ""})
            subprocess.run(["git", "init", "-q", str(Path(folder) / "r")], check=True)
            self.assertEqual(sorted(self.files(scan.scan(folder))), ["r/a.py"])

    def test_missing_git_is_reported(self):
        with mock.patch.object(scan.subprocess, "run", side_effect=FileNotFoundError):
            result = self.scan({".git/HEAD": "", "a.py": ""})
        self.assertIn("n'a pas pu être appliqué", result["warnings"][0])

    def test_handwritten_code_that_mentions_generation(self):
        files = self.files(self.scan({
            "README.md": "* Auto-generated API client", "m.py": "# auto-generated primary key\nid = 1",
            "t.sql": "-- auto-generated id\n", "c.yml": "# Settings. Do not edit in production without review\n",
            "g.py": '# Header "DO NOT EDIT" added to every output\n',
        }))
        self.assertEqual([path for path, node in files.items() if node.get("generated")], [])

    def test_broken_notebook_does_not_stop_the_scan(self):
        half = '{"cells": [{"cell_type": "markdown", "source": ["Un texte \\ud83d coupé"]}]}'
        files = self.files(self.scan({"deep.ipynb": "[" * 200_000, "half.ipynb": half}))
        self.assertIsNone(files["deep.ipynb"]["doc"])
        json.dumps(files, ensure_ascii=False).encode("utf-8")

    def test_generated_code_is_recognised(self):
        files = self.files(self.scan({
            "A.java": "/**\n * @generated\n */\nclass A {}",
            "B.java": "/**\n * @generated\n */\nclass B {\n /** @generated NOT */ int x; }",
            "c.go": "// Code generated by tool. DO NOT EDIT.\npackage c",
            "src-gen/D.java": "class D {}",
            "e.py": 'MARK = "@generated"\n# Repère le code qui porte la marque.\n',
        }))
        self.assertEqual({path for path, node in files.items() if node.get("generated")},
                         {"A.java", "c.go", "src-gen/D.java"})

    def test_scripts_notebooks_and_models_are_recognised(self):
        notebook = json.dumps({"cells": [{"cell_type": "markdown", "source": ["# Titre\n", "\n", "Compare deux calculs."]}]})
        files = self.files(self.scan({
            "deploy": "#!/usr/bin/env bash\n# Met le site en ligne.\n", "tool": "#!/usr/bin/env python3\n", "data": "x",
            "n.ipynb": notebook, "bad.ipynb": "{", "m.ecore": "<x/>",
            "a.mtl": "[module a('x')]", "b.mtl": "newmtl Mat",
        }))
        self.assertEqual({path: node["language"] for path, node in files.items()},
                         {"deploy": "Shell", "tool": "Python", "data": None, "n.ipynb": "Notebook",
                          "bad.ipynb": "Notebook", "m.ecore": "Ecore", "a.mtl": "Acceleo", "b.mtl": None})
        self.assertEqual(files["deploy"]["doc"], "Met le site en ligne.")
        self.assertEqual(files["n.ipynb"]["doc"], "Compare deux calculs.")

    def test_comment_of_a_secret_file_is_not_read(self):
        names = ("secrets.yml", "secrets/prod.yml", "secrets.sh", "credentials.py", "apikey.toml")
        files = self.files(self.scan({**dict.fromkeys(names, "# mot de passe : 1234\n"), "ci.yml": "# Lance les tests\n"}))
        self.assertNotIn("1234", json.dumps([files[name] for name in names]))
        self.assertEqual(files["ci.yml"]["doc"], "Lance les tests")

    def test_several_repositories_are_reported(self):
        result = self.scan({"a/.git/HEAD": "", "a/x.py": "", "b/.git/HEAD": "", "b/y.py": ""})
        self.assertTrue(any("2 dépôts git" in warning for warning in result["warnings"]))

    def test_summary_lists_what_is_left_to_describe(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as output:
            make_project(Path(folder) / "p", {
                "app.py": "import util", "util.py": '"""Fonctions communes."""', "src-gen/g.py": ""})
            scan.main([str(Path(folder) / "p"), "-o", str(Path(folder) / "s.json")])
        text = output.getvalue()
        self.assertIn("- app.py (1 l., utilisé par 0) : À DÉCRIRE", text)
        self.assertIn("- util.py (1 l., utilisé par 1) : Fonctions communes.", text)
        self.assertNotIn("g.py", text)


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

    def test_functions_used_without_import(self):
        links, _ = self.links({
            "Log.swift": "let log = 1\nprivate func hidden() {}", "Run.swift": "func start() { log.info() }",
            "Own.swift": "func f() { let log = 2; print(log); hidden(); x.log() }",
            "db/a.go": "package db\nfunc Open() { helper() }", "db/b.go": "package db\nfunc helper() {}",
            "db/a_test.go": "package db\nfunc fixture() { Open() }", "db/c.go": "package db\nfunc other() { fixture() }",
            "web/d.go": "package web\nfunc x() { helper() }",
        })
        self.assertEqual(links, [("Run.swift", "Log.swift"), ("db/a.go", "db/b.go"), ("db/a_test.go", "db/a.go")])

    def test_common_names_do_not_create_links(self):
        links, _ = self.links({
            "main.go": "package main\nfunc main() { run() }", "run.go": "package main\nfunc run() { x := `helper` }",
            "helper.go": "package main\nfunc helper() {}",
            "Package.swift": "let package = Package()", "V.swift": "let version = 1\nfunc item() {}",
            "A.swift": 'package func hello() {}\nlet t = """\nversion\n"""',
            "B.swift": "func f() { let (a, version) = h(); xs.map { item in item.id } }",
            "i.sh": "#!/bin/sh\ncurl https://bun.sh/install.sh | sh\nsource /etc/env.sh\n", "install.sh": "", "lib/env.sh": "",
        })
        self.assertEqual(links, [("main.go", "run.go")])

    def test_large_data_table_is_fast(self):
        start = time.perf_counter()
        self.links({"t.go": "package t\nvar T = []byte{" + "0x1f, " * 100_000 + "}",
                    "t.swift": "let t = [" + "0x1f, " * 100_000 + "]"})
        self.assertLess(time.perf_counter() - start, 5)

    def test_script_without_extension_is_linked(self):
        links, _ = self.links({"tool": "#!/usr/bin/env python3\nimport util\n", "util.py": ""})
        self.assertEqual(links, [("tool", "util.py")])

    def test_files_named_in_a_program(self):
        links, _ = self.links({
            "run.sh": '#!/bin/sh\n# voir old.py\npython3 "$DIR/tools/build.py" && cat README.md\n', "README.md": "",
            "tools/build.py": 'PAGE = "page.css"\nDOC = "README.md"', "old.py": "", "assets/page.css": "",
        })
        self.assertEqual(links, [("run.sh", "tools/build.py"), ("tools/build.py", "assets/page.css")])

    def test_import_after_a_change_of_sys_path(self):
        links, _ = self.links({
            "scripts/tool.py": "", "scripts/json.py": "",
            "tests/test_tool.py": "import sys\nsys.path.insert(0, 'x')\nimport tool\nimport json",
            "tests/test_other.py": "import tool",
        })
        self.assertEqual(links, [("tests/test_tool.py", "scripts/tool.py")])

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
