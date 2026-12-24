#!/usr/bin/env python3
"""Relève la structure d'un projet et l'écrit en JSON."""

import argparse
import ast
import json
import os
import sys
import tempfile
from pathlib import Path

from links import find_links, header_comment

IGNORED_DIRS = {
    "__pycache__", "node_modules", "vendor", "venv", "env",
    "dist", "build", "target", "out", "_build",
}

LANGUAGES = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java",
    ".c": "C", ".h": "C", ".cpp": "C++", ".hpp": "C++", ".rs": "Rust",
    ".go": "Go", ".swift": "Swift", ".kt": "Kotlin", ".ml": "OCaml",
    ".rb": "Ruby", ".php": "PHP", ".sh": "Shell", ".html": "HTML",
    ".svelte": "Svelte", ".css": "CSS", ".sql": "SQL", ".nix": "Nix", ".md": "Markdown",
    ".json": "JSON", ".yml": "YAML", ".yaml": "YAML", ".toml": "TOML",
}

MAX_COUNTED_BYTES = 1_000_000

GENERATOR = "CodeView"
# Début exact des pages produites : sert à les reconnaître sans se fier à une citation.
PAGE_HEADER = ('<!DOCTYPE html>\n<html lang="fr">\n<head>\n<meta charset="utf-8">\n'
               f'<meta name="generator" content="{GENERATOR}">\n')


def is_page(path):
    try:
        with open(path, "rb") as file:
            return file.read(len(PAGE_HEADER)) == PAGE_HEADER.encode()
    except OSError:
        return False


def is_scan(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("generator") == GENERATOR


def write_output(path, text, is_ours):
    """Écrit le fichier d'un bloc, sans jamais remplacer un fichier d'une autre origine."""
    path = Path(path)
    if path.is_symlink() or (path.exists() and not is_ours(path)):
        raise FileExistsError(f"{path} existe et n'a pas été créé par CodeView : non écrasé.")
    # Encoder avant d'ouvrir : un texte invalide ne doit pas vider un fichier existant.
    data = text.encode("utf-8")
    handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def count_lines(path):
    """Nombre de lignes, ou None si le fichier est binaire, trop gros ou illisible."""
    try:
        if path.stat().st_size > MAX_COUNTED_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data:
        return None
    return len(data.splitlines())


def is_ignored(path):
    # Les liens symboliques sont écartés pour ne pas boucler ni sortir du projet.
    if path.name.startswith(".") or path.is_symlink():
        return True
    return path.is_dir() and path.name in IGNORED_DIRS


def scan_tree(directory, root, warnings):
    """Parcours récursif : un dossier contient des dossiers et des fichiers."""
    try:
        entries = sorted(directory.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
    except OSError as error:
        warnings.append(f"Dossier illisible : {directory} ({error.strerror})")
        return []
    children = []
    for entry in entries:
        if is_ignored(entry):
            if entry.name in IGNORED_DIRS - {"__pycache__"} and entry.is_dir():
                warnings.append(f"Dossier ignoré : {entry.relative_to(root).as_posix()}")
            continue
        if entry.is_file() and entry.suffix.lower() == ".html" and is_page(entry):
            continue
        node = {"name": entry.name, "path": entry.relative_to(root).as_posix()}
        if entry.is_dir():
            node["type"] = "dir"
            node["children"] = scan_tree(entry, root, warnings)
        elif entry.is_file():
            node["type"] = "file"
            node["language"] = LANGUAGES.get(entry.suffix.lower())
            node["lines"] = count_lines(entry)
        else:
            warnings.append(f"Entrée illisible : {node['path']}")
            continue
        children.append(node)
    return children


def iter_files(nodes):
    for node in nodes:
        if node["type"] == "dir":
            yield from iter_files(node["children"])
        else:
            yield node


def module_names(path):
    """Découpe 'pkg/mod.py' en ('pkg', 'mod') ; un __init__.py désigne son dossier."""
    parts = path[: -len(".py")].split("/")
    if parts[-1] == "__init__":
        parts.pop()
    return tuple(parts)


def imported_names(tree, importer):
    """Noms de modules importés, chacun avec ses variantes de la plus précise à la moins précise."""
    package = tuple(importer.split("/")[:-1])
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield [tuple(alias.name.split("."))], False
        elif isinstance(node, ast.ImportFrom):
            base = tuple(node.module.split(".")) if node.module else ()
            relative = node.level > 0
            if relative:
                if node.level - 1 > len(package):
                    continue
                base = package[: len(package) - node.level + 1] + base
            # "from pkg import x" : x est soit un sous-module, soit un nom défini dans pkg.
            for alias in node.names:
                yield [base + (alias.name,), base], relative


def resolve(candidates, relative, importer, modules, packages):
    folder = tuple(importer.split("/")[:-1])
    # Un import absolu peut partir du dossier du fichier, d'un dossier parent ou de src/.
    parents = [folder[:length] for length in range(len(folder), -1, -1)]
    prefixes = [()] if relative else parents + [("src",)]
    standard = getattr(sys, "stdlib_module_names", ())
    for name in candidates:
        for prefix in prefixes:
            # Dans un paquet, "import logging" vise la bibliothèque standard, pas le voisin.
            if not relative and name[0] in standard and prefix in packages:
                continue
            target = modules.get(prefix + name)
            if target:
                return target
    return None


def find_dependencies(root, files, warnings):
    """Liens {from, to} entre les fichiers Python du projet."""
    python_files = [f["path"] for f in files if f["path"].endswith(".py")]
    modules = {module_names(path): path for path in python_files}
    packages = {module_names(p) for p in python_files if p.split("/")[-1] == "__init__.py"}
    links = set()
    for path in python_files:
        try:
            tree = ast.parse((root / path).read_bytes())
        except (OSError, SyntaxError, ValueError) as error:
            warnings.append(f"Imports non analysés : {path} ({type(error).__name__})")
            continue
        for candidates, relative in imported_names(tree, path):
            target = resolve(candidates, relative, path, modules, packages)
            if target and target != path:
                links.add((path, target))
    return [{"from": a, "to": b} for a, b in sorted(links)]


def read_sources(root, files):
    """Texte des fichiers lisibles : ceux dont on a pu compter les lignes."""
    sources = {}
    for node in files:
        if node["lines"] is not None and (node["language"] or node["name"] == "go.mod"):
            try:
                text = (root / node["path"]).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            sources[node["path"]] = node["language"], text
    return sources


def scan(root):
    root = Path(root).resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Ce n'est pas un dossier : {root}")
    warnings = []
    tree = scan_tree(root, root, warnings)
    files = list(iter_files(tree))
    languages = {}
    for node in files:
        if node["language"]:
            languages[node["language"]] = languages.get(node["language"], 0) + 1
    sources = read_sources(root, files)
    for node in files:
        # Un Markdown commence par un titre et un JSON n'a pas de commentaire.
        if node["path"] in sources and node["language"] not in ("Markdown", "JSON"):
            node["doc"] = header_comment(sources[node["path"]][1])
    dependencies = find_dependencies(root, files, warnings)
    dependencies += [{"from": a, "to": b} for a, b in find_links(sources)]
    return {
        "generator": GENERATOR,
        "name": root.name,
        "tree": tree,
        "file_count": len(files),
        "languages": languages,
        "dependencies": dependencies,
        "warnings": warnings,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", help="dossier du projet à analyser")
    parser.add_argument("-o", "--output", help="fichier JSON (sinon sortie standard)")
    args = parser.parse_args(argv)
    try:
        result = scan(args.project)
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            write_output(args.output, text, is_scan)
        else:
            print(text)
    except (OSError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
