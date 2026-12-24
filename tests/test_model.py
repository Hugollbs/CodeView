import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import model  # noqa: E402


def make_tree(paths):
    """Arborescence au format de scan.py, à partir d'une liste de chemins."""
    root = []
    for path in paths:
        nodes, parts = root, path.split("/")
        for depth, name in enumerate(parts):
            here = "/".join(parts[: depth + 1])
            node = next((n for n in nodes if n["path"] == here), None)
            if node is None:
                node = {"name": name, "path": here}
                if depth == len(parts) - 1:
                    node.update(type="file", language="Python", lines=1)
                else:
                    node.update(type="dir", children=[])
                nodes.append(node)
            nodes = node.get("children")
    return root


def build(paths, links=(), descriptions=None):
    data = {"tree": make_tree(paths), "dependencies": [{"from": a, "to": b} for a, b in links]}
    return model.build_model(data, descriptions or {})


class ModelTest(unittest.TestCase):
    def test_flat_project_is_sorted_by_role(self):
        result = build(["main.py", "a.py", "b.py", "test_a.py", "notes.py"],
                       [("main.py", "a.py"), ("a.py", "b.py"), ("test_a.py", "a.py")])
        zones = {z["title"]: z["blocks"] for z in result["zones"]}
        self.assertEqual(zones, {"Points d'entrée": ["main.py"], "Cœur": ["a.py"], "Socle": ["b.py"],
                                 "Tests": ["test_a.py"], "À part": ["notes.py"]})
        self.assertEqual([link["kind"] for link in result["links"]], ["code", "code", "test"])

    def test_file_used_only_by_tests_is_a_foundation(self):
        result = build(["util.py", "test_util.py"], [("test_util.py", "util.py")])
        self.assertEqual({b["id"]: b["role"] for b in result["blocks"]}, {"util.py": "base", "test_util.py": "test"})

    def test_large_folder_stays_one_block_that_lists_its_files(self):
        paths = [f"big/f{i}.py" for i in range(model.MAX_BLOCKS + 5)] + ["app/main.py"]
        result = build(paths, [("app/main.py", "big/f1.py"), ("app/main.py", "big/f2.py")])
        big = next(b for b in result["blocks"] if b["id"] == "big")
        self.assertEqual(big["fileCount"], model.MAX_BLOCKS + 5)
        self.assertEqual(len(result["links"]), 1)

    def test_nested_folders_give_few_zones_and_clear_names(self):
        paths = [f"mods/mod{i}/src/fr/n7/{name}.py" for i in range(12) for name in "abcd"]
        result = build(paths)
        self.assertEqual([b["name"] for b in result["blocks"]][-1], "mod11")
        self.assertLessEqual(len(result["zones"]), model.MAX_ZONES)
        placed = [path for zone in result["zones"] for path in zone["blocks"]]
        self.assertEqual(sorted(placed), sorted(b["id"] for b in result["blocks"]))

    def test_generated_folders_share_one_block_in_their_own_zone(self):
        tree = make_tree(["m/hand/a.java", "m/hand/b.java", "m/g1/x.java", "m/g2/y.java", "m/g3/z.java", "main.py"])
        for module in tree[0]["children"] if tree[0]["type"] == "dir" else tree[1]["children"]:
            if module["name"].startswith("g"):
                module["children"][0]["generated"] = True
        result = model.build_model({"tree": tree, "dependencies": []}, {})
        group = next(b for b in result["blocks"] if b["id"] == "m/(générés)")
        self.assertEqual([f["name"] for f in group["files"]], ["g1/x.java", "g2/y.java", "g3/z.java"])
        self.assertEqual((result["zones"][-1]["title"], result["zones"][-1]["blocks"]), ("Généré", ["m/(générés)"]))

    def test_blocks_with_the_same_name_show_their_folder(self):
        result = build(["login/page.js", "home/page.js", "app.js"])
        self.assertEqual(sorted(b["name"] for b in result["blocks"]), ["app.js", "home/page.js", "login/page.js"])

    def test_shared_start_of_module_names_is_removed(self):
        names = ["fr.n7.app.grid", "fr.n7.app.grid.ui", "fr.n7.app.view/src-gen", "docs"]
        self.assertEqual(model.common_prefix(names), "fr.n7.app.")
        self.assertEqual(model.common_prefix(["fr.n7.app", "fr.n7.app.ui", "fr.n7.app.db"]), "fr.n7.")
        self.assertEqual(model.common_prefix(names + ["org.other.tool"]), "")
        self.assertEqual(model.common_prefix(["a.b.c", "a.b.d"]), "")

    def test_import_cycle_does_not_block_the_layout(self):
        result = build(["a.py", "b.py"], [("a.py", "b.py"), ("b.py", "a.py")])
        self.assertEqual(len(result["blocks"]), 2)
        chain = [str(i) for i in range(1500)]
        self.assertEqual(model.levels(chain, list(zip(chain, chain[1:])))["1499"], 1499)

    def test_explanation_order(self):
        node = {"name": "README.md", "path": "README.md", "type": "file", "doc": "En-tête"}
        self.assertEqual(model.explain(node, {"README.md": "Claude"}), ("Claude", "claude"))
        self.assertEqual(model.explain(node, {}), ("En-tête", "header"))
        self.assertEqual(model.explain({**node, "doc": None}, {})[1], "known")
        self.assertEqual(model.explain({**node, "doc": None, "name": "x.py"}, {}), ("", "none"))

    def test_empty_project(self):
        self.assertEqual(build([])["blocks"], [])


if __name__ == "__main__":
    unittest.main()
