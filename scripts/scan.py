#!/usr/bin/env python3
"""Relève la structure d'un projet et l'écrit en JSON."""

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from links import clean_comment, find_links, header_comment
from summary import summarize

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
    ".mjs": "JavaScript", ".cjs": "JavaScript", ".kts": "Kotlin", ".ipynb": "Notebook", ".tex": "LaTeX",
    ".ecore": "Ecore", ".ocl": "OCL", ".xtext": "Xtext", ".xtend": "Xtend", ".mtl": "Acceleo",
    ".odesign": "Sirius", ".atl": "ATL",
    ".json": "JSON", ".yml": "YAML", ".yaml": "YAML", ".toml": "TOML",
}

# Programme nommé sur la première ligne d'un script sans extension.
INTERPRETERS = re.compile(rb"^#!.*?\b(?:(python)|(node)|((?:ba|z|da)?sh))")

# Dossiers où les outils écrivent leur code, et mentions qu'ils laissent dans un commentaire.
GENERATED_FOLDERS = {"src-gen", "xtend-gen", "generated", "__generated__"}
GENERATED_MARK = re.compile(
    r"^[ \t]*(?:/?\*+|//+|#+|<!--|--)[ \t]*(?:@generated\b|.*\b(?:do not edit|auto-?generated|généré automatiquement)\b)",
    re.I | re.M)
GENERATED_HEAD = 6_000

# Leur contenu n'est jamais lu, même pour en tirer un commentaire.
SENSITIVE = re.compile(r"secret|credential|keystore|token|password", re.I)
DATA_LANGUAGES = {"JSON", "YAML", "TOML"}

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


def language_of(path):
    language = LANGUAGES.get(path.suffix.lower())
    if language or path.suffix:
        return language
    try:
        with open(path, "rb") as file:
            found = INTERPRETERS.match(file.read(100))
    except OSError:
        return None
    return ("Python", "JavaScript", "Shell")[found.lastindex - 1] if found else None


def ignored_by_git(root, paths):
    """Chemins que le .gitignore écarte ; aucun hors d'un dépôt ou sans git."""
    try:
        # Sans -v, un fichier suivi malgré le .gitignore n'est pas renvoyé.
        result = subprocess.run(["git", "-C", str(root), "check-ignore", "-z", "--stdin"],
                                input="\0".join(paths).encode(errors="surrogateescape"), capture_output=True)
    except OSError:
        return set()
    if result.returncode != 0:
        return set()
    return set(result.stdout.decode(errors="surrogateescape").split("\0")) - {""}


def without(nodes, ignored):
    """Arbre sans les fichiers écartés ni les dossiers qu'ils laissent vides."""
    kept = []
    for node in nodes:
        if node["path"] in ignored:
            continue
        if node["type"] == "dir" and node["children"]:
            node = {**node, "children": without(node["children"], ignored)}
            if not node["children"]:
                continue
        kept.append(node)
    return kept


def drop_ignored(root, tree, warnings):
    files = [node["path"] for node in iter_files(tree)]
    ignored = ignored_by_git(root, files)
    # Tout est écarté : le projet est lui-même un dossier ignoré d'un dépôt plus grand.
    if not ignored or len(ignored) == len(files):
        return tree
    warnings.append(f"Fichiers ignorés par git, non montrés : {len(ignored)}")
    return without(tree, ignored)


def is_generated(path, text):
    if GENERATED_FOLDERS.intersection(path.split("/")[:-1]):
        return True
    # "@generated NOT" : convention d'Eclipse pour un code généré puis repris à la main.
    return bool(GENERATED_MARK.search(text[:GENERATED_HEAD])) and "@generated NOT" not in text


def notebook_comment(text):
    """Premier texte rédigé d'un notebook."""
    try:
        cells = json.loads(text)["cells"]
        texts = ["".join(cell["source"]) for cell in cells if cell["cell_type"] == "markdown"]
    except (ValueError, KeyError, TypeError):
        return None
    paragraphs = [part for text in texts for part in text.split("\n\n") if not part.lstrip().startswith("#")]
    return clean_comment(paragraphs[0]) if paragraphs else None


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
            if (entry / ".git").exists():
                node["repository"] = True
            node["children"] = scan_tree(entry, root, warnings)
        elif entry.is_file():
            node["type"] = "file"
            node["language"] = language_of(entry)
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


def iter_folders(nodes):
    for node in nodes:
        if node["type"] == "dir":
            yield node
            yield from iter_folders(node["children"])


def module_names(path):
    """Découpe 'pkg/mod.py' en ('pkg', 'mod') ; un __init__.py désigne son dossier."""
    parts = path[: -len(".py")].split("/")
    if parts[-1] == "__init__":
        parts.pop()
    return tuple(parts)


def changes_import_path(tree):
    """Vrai si le programme modifie sys.path : ses imports peuvent viser n'importe quel dossier."""
    return any(isinstance(node, ast.Attribute) and node.attr == "path"
               and isinstance(node.value, ast.Name) and node.value.id == "sys" for node in ast.walk(tree))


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
    by_name = {}
    for path in python_files:
        by_name.setdefault(module_names(path)[-1:], []).append(path)
    links = set()
    for path in python_files:
        try:
            tree = ast.parse((root / path).read_bytes())
        except (OSError, SyntaxError, ValueError) as error:
            warnings.append(f"Imports non analysés : {path} ({type(error).__name__})")
            continue
        free_path = changes_import_path(tree)
        for candidates, relative in imported_names(tree, path):
            target = resolve(candidates, relative, path, modules, packages)
            if not target and free_path and not relative:
                # Un seul fichier de ce nom dans le projet : c'est forcément lui.
                same_name = by_name.get(candidates[-1][:1], [])
                standard = candidates[-1][0] in getattr(sys, "stdlib_module_names", ())
                target = same_name[0] if len(same_name) == 1 and not standard else None
            if target and target != path:
                links.add((path, target))
    return [{"from": a, "to": b} for a, b in sorted(links)]


def read_sources(root, files):
    """Texte des fichiers lisibles : ceux dont on a pu compter les lignes."""
    sources = {}
    for node in files:
        if node["language"] in DATA_LANGUAGES and SENSITIVE.search(node["name"]):
            continue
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
    tree = drop_ignored(root, scan_tree(root, root, warnings), warnings)
    repositories = [node["path"] for node in iter_folders(tree) if node.get("repository")]
    if len(repositories) > 1:
        warnings.append(f"{len(repositories)} dépôts git indépendants : une page par dépôt serait plus claire "
                        f"({', '.join(repositories)})")
    files = list(iter_files(tree))
    languages = {}
    for node in files:
        if node["language"]:
            languages[node["language"]] = languages.get(node["language"], 0) + 1
    sources = read_sources(root, files)
    for node in files:
        if node["path"] not in sources:
            continue
        text = sources[node["path"]][1]
        if is_generated(node["path"], text):
            node["generated"] = True
        elif node["language"] == "Notebook":
            node["doc"] = notebook_comment(text)
        # Un Markdown commence par un titre et un JSON n'a pas de commentaire.
        elif node["language"] not in ("Markdown", "JSON", "LaTeX"):
            node["doc"] = header_comment(text)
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
            print(summarize(result))
        else:
            print(text)
    except (OSError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
