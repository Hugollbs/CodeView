import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import render  # noqa: E402


def project(tree=(), dependencies=()):
    return {
        "generator": "CodeView",
        "name": "demo",
        "tree": list(tree),
        "file_count": len(tree),
        "languages": {},
        "dependencies": [{"from": a, "to": b} for a, b in dependencies],
        "warnings": [],
    }


def file_node(name):
    return {"name": name, "path": name, "type": "file", "language": None, "lines": 3}


class RenderTest(unittest.TestCase):
    def test_names_and_descriptions_are_escaped(self):
        page = render.render(project([file_node("<a>.py")]),
                             {"summary": "<script>", "paths": {"<a>.py": "x & y"}})
        self.assertNotIn("<a>.py", page)
        self.assertNotIn("<script>", page)
        self.assertIn("x &amp; y", page)

    def test_empty_project(self):
        page = render.render(project())
        self.assertIn("Projet vide", page)
        self.assertIn("Aucune dépendance", page)

    def test_description_of_unknown_path_is_refused(self):
        with self.assertRaises(ValueError):
            render.render(project(), {"paths": {"ghost.py": "?"}})

    def test_columns_follow_imports_and_cycles_are_marked(self):
        column, cycles = render.layers(["a", "b", "c"], [("a", "b"), ("b", "c"), ("a", "c")])
        self.assertEqual(column, {"a": 0, "b": 1, "c": 2})
        self.assertEqual(cycles, set())
        _, cycles = render.layers(["a", "b"], [("a", "b"), ("b", "a")])
        self.assertEqual(cycles, {("b", "a")})

    def test_large_graph_is_grouped_by_folder(self):
        links = [(f"app/f{i}.py", f"lib/g{i}.py") for i in range(20)]
        nodes, edges = render.graph_of(project(dependencies=links))
        self.assertEqual(nodes, ["app", "lib"])
        self.assertEqual(edges, [("app", "lib")])

    def test_large_flat_folder_keeps_its_graph(self):
        links = [(f"f{i}.py", f"f{i + 1}.py") for i in range(35)]
        nodes, edges = render.graph_of(project(dependencies=links))
        self.assertEqual((len(nodes), len(edges)), (36, 35))

    def test_malformed_input_is_a_clear_error(self):
        bad = [[1], {"sumary": "x"}, {"summary": 3}, {"paths": None}, {"paths": ["a"]}]
        for notes in bad:
            with self.assertRaises(ValueError, msg=repr(notes)):
                render.render(project(), notes)
        with self.assertRaises(ValueError):
            render.render({})

    def test_foreign_file_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "index.html"
            path.write_text("mine", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                render.write_page(path, render.render(project()))
            self.assertEqual(path.read_text(encoding="utf-8"), "mine")
            page = Path(root) / "architecture.html"
            render.write_page(page, render.render(project()))
            render.write_page(page, render.render(project()))

    def test_quoted_marker_symlink_and_bad_text_are_safe(self):
        with tempfile.TemporaryDirectory() as root:
            quoting = Path(root) / "notes.html"
            quoting.write_text('<meta name="generator" content="CodeView">', encoding="utf-8")
            link = Path(root) / "link.html"
            link.symlink_to(Path(root) / "elsewhere.html")
            for path in (quoting, link):
                with self.assertRaises(FileExistsError):
                    render.write_page(path, render.render(project()))
            page = Path(root) / "architecture.html"
            render.write_page(page, render.render(project()))
            before = page.read_bytes()
            with self.assertRaises(UnicodeEncodeError):
                render.write_page(page, render.render(project(), {"summary": "\ud800"}))
            self.assertEqual(page.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
