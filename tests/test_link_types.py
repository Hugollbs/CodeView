import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import links  # noqa: E402
import model  # noqa: E402


def types(sources):
    return {(a, b): kind for a, b, kind in links.find_links(sources)}


class LinkTypesTest(unittest.TestCase):
    def test_inheritance_is_told_apart_from_use(self):
        found = types({
            "Store.swift": ("Swift", "protocol Store {}"),
            "Clock.swift": ("Swift", "struct Clock {}"),
            "Disk.swift": ("Swift", "final class Disk: Store {\n let c = Clock()\n}"),
        })
        self.assertEqual(found, {("Disk.swift", "Store.swift"): "herite", ("Disk.swift", "Clock.swift"): "utilise"})

    def test_explicit_java_import_is_an_import(self):
        found = types({
            "a/Box.java": ("Java", "package a;\npublic class Box {}"),
            "b/Main.java": ("Java", "package b;\nimport a.Box;\nclass Main { Box box; }"),
        })
        self.assertEqual(found, {("b/Main.java", "a/Box.java"): "import"})

    def test_running_a_file_is_told_apart_from_naming_it(self):
        found = types({
            "go.sh": ("Shell", "python3 tool.py\necho \"voir notes.sh\"\n"),
            "tool.py": ("Python", "x = 1"),
            "notes.sh": ("Shell", "true"),
        })
        self.assertEqual(found, {("go.sh", "tool.py"): "lance", ("go.sh", "notes.sh"): "cite"})

    def test_page_loads_scripts_and_cites_pages(self):
        found = types({
            "index.html": ("HTML", '<script src="app.js"></script><a href="help.html">?</a>'),
            "app.js": ("JavaScript", ""),
            "help.html": ("HTML", ""),
        })
        self.assertEqual(found, {("index.html", "app.js"): "charge", ("index.html", "help.html"): "cite"})

    def test_generation_is_a_link_that_does_not_change_roles(self):
        def file(path, **extra):
            return {"name": path, "path": path, "type": "file", "language": "Python", "lines": 1, **extra}
        tree = [file("model.py"), file("out.py", generated=True, origin={"tool": "t", "why": "w", "source": "model.py"})]
        result = model.build_model({"tree": tree, "dependencies": []}, {})
        self.assertEqual([(l["from"], l["to"], l["types"]) for l in result["links"]], [("model.py", "out.py", ["genere"])])
        self.assertEqual({b["role"] for b in result["blocks"]}, {"alone"})


if __name__ == "__main__":
    unittest.main()
