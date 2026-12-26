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
import unicodedata
from pathlib import Path

from generated import annotate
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
INTERPRETERS = re.compile(rb"^#!.*?\b(?:(python)[\d.]*|(node)|((?:ba|z|da)?sh))(?=\s|$)")

# Dossiers où les outils écrivent leur code, et mentions qu'ils laissent dans un commentaire.
GENERATED_FOLDERS = {"src-gen", "xtend-gen", "generated", "__generated__"}
# "auto-generated" seul ne suffit pas : on le lit aussi dans du code écrit à la main.
GENERATED_MARK = re.compile(r"^[ \t]*(?:/?\*+|//+|#+|<!--|--)[ \t]*@generated\b", re.M)
GENERATED_HEADER = re.compile(
    r"^[ \t]*(?:/?\*+|//+|#+|<!--|--)[ \t]*(?:.*\bgenerated\b.*\bdo not (?:edit|modify)\b"
    r"|.*\bdo not (?:edit|modify)\b.*\bgenerated\b"
    r"|(?:this |ce )?(?:file|code|fichier)\b.*\b(?:auto-?generated|automatically generated|généré automatiquement)\b)",
    re.I | re.M)
GENERATED_HEAD = 6_000
GENERATED_HEADER_LINES = 10

# Dossiers de sortie : montrés avec leur nombre de fichiers, sans jamais lire ni nommer leur contenu.
OUTPUT_FOLDERS = {
    "bin": "la compilation", "build": "la compilation", ".build": "la compilation", "target": "la compilation",
    "dist": "la préparation d'une version à distribuer", "out": "la compilation",
    "node_modules": "l'installation des bibliothèques",
}
# Au-delà, on arrête de compter : un dossier de dépendances peut être énorme.
MAX_OUTPUT_FILES = 10_000

# Leur contenu n'est jamais relevé, même un commentaire. Vaut aussi pour un dossier "secrets".
SENSITIVE = re.compile(
    r"(?:^|[._-])(?:secrets?|credentials?|keystore|api[_-]?keys?|tokens?|passwords?|passwd)(?:[._-]|$)", re.I)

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
    if path.suffix and language != "Acceleo":
        return language
    try:
        with open(path, "rb") as file:
            head = file.read(4_000)
    except OSError:
        return None
    if language == "Acceleo":
        # ".mtl" désigne aussi les matériaux d'un objet 3D.
        return language if b"[module" in head or b"[template" in head else None
    found = INTERPRETERS.match(head)
    return ("Python", "JavaScript", "Shell")[found.lastindex - 1] if found else None


def ignored_by_git(repository, paths, warnings):
    """Chemins, relatifs au dépôt, que son .gitignore écarte ; aucun hors d'un dépôt."""
    # macOS décompose les accents des noms de fichiers, pas git.
    names = {unicodedata.normalize("NFC", path) if sys.platform == "darwin" else path: path for path in paths}
    try:
        # Sans -v, un fichier suivi malgré le .gitignore n'est pas renvoyé.
        result = subprocess.run(["git", "-C", str(repository), "check-ignore", "-z", "--stdin"],
                                input="\0".join(names).encode(errors="surrogateescape"), capture_output=True,
                                env={**os.environ, "LC_ALL": "C"})
        failed = result.returncode not in (0, 1) and b"not a git repository" not in result.stderr
    except OSError:
        failed, result = (repository / ".git").exists(), None
    if failed:
        warnings.append(f"Le .gitignore de {repository.name} n'a pas pu être appliqué : "
                        "des fichiers ignorés par git peuvent apparaître.")
    if failed or result is None or result.returncode != 0:
        return set()
    found = result.stdout.decode(errors="surrogateescape").split("\0")
    return {names[name] for name in found if name in names}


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


def paths_by_repository(nodes, repository=""):
    """Couples (dépôt, chemin). Un dépôt imbriqué est aussi donné à son parent, qui peut l'ignorer."""
    for node in nodes:
        if node["type"] == "file":
            yield repository, node["path"]
        elif node.get("repository"):
            yield repository, node["path"]
            yield from paths_by_repository(node["children"], node["path"])
        else:
            yield from paths_by_repository(node["children"], repository)


def drop_ignored(root, tree, warnings):
    groups = {}
    for repository, path in paths_by_repository(tree):
        groups.setdefault(repository, []).append(path)
    ignored = set()
    for repository, paths in groups.items():
        start = len(repository) + 1 if repository else 0
        found = ignored_by_git(root / repository, [path[start:] for path in paths], warnings)
        # Tout est écarté : le projet est lui-même un dossier ignoré d'un dépôt plus grand.
        if repository or len(found) < len(paths):
            ignored.update(path for path in paths if path[start:] in found)
    kept = without(tree, ignored)
    dropped = len(list(iter_files(tree))) - len(list(iter_files(kept)))
    if dropped:
        warnings.append(f"Fichiers ignorés par git, non montrés : {dropped}")
    return kept


def is_sensitive(path):
    return any(SENSITIVE.search(part) for part in path.split("/"))


def is_generated(path, language, text):
    if GENERATED_FOLDERS.intersection(path.split("/")[:-1]):
        return True
    if language == "Markdown":
        return False
    head = text[:GENERATED_HEAD]
    if GENERATED_HEADER.search("\n".join(head.splitlines()[:GENERATED_HEADER_LINES])):
        return True
    # "@generated NOT" : convention d'Eclipse pour un code généré puis repris à la main.
    return bool(GENERATED_MARK.search(head)) and "@generated NOT" not in text


def notebook_comment(text):
    """Premier texte rédigé d'un notebook."""
    try:
        cells = json.loads(text)["cells"]
        texts = ["".join(cell["source"]) for cell in cells if cell["cell_type"] == "markdown"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    # Une moitié d'emoji, permise en JSON, ne peut pas s'écrire dans un fichier.
    texts = [text.encode("utf-8", "replace").decode() for text in texts]
    paragraphs = [part for text in texts for part in text.split("\n\n") if not part.lstrip().startswith("#")]
    return clean_comment(paragraphs[0]) if paragraphs else None


def is_ignored(path):
    # Les liens symboliques sont écartés pour ne pas boucler ni sortir du projet.
    if path.name.startswith(".") or path.is_symlink():
        return True
    return path.is_dir() and path.name in IGNORED_DIRS


def output_folder(directory, root):
    count = 0
    for _, _, names in os.walk(directory):
        count += len(names)
        if count >= MAX_OUTPUT_FILES:
            break
    return {"path": directory.relative_to(root).as_posix(), "output": {"files": min(count, MAX_OUTPUT_FILES), "by": OUTPUT_FOLDERS[directory.name]}}


def scan_tree(directory, root, warnings, outputs=None):
    """Parcours récursif : un dossier contient des dossiers et des fichiers."""
    try:
        entries = sorted(directory.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
    except OSError as error:
        warnings.append(f"Dossier illisible : {directory} ({error.strerror})")
        return []
    children = []
    for entry in entries:
        if is_ignored(entry):
            if outputs is not None and entry.name in OUTPUT_FOLDERS and entry.is_dir() and not entry.is_symlink():
                outputs.append(output_folder(entry, root))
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
            node["children"] = scan_tree(entry, root, warnings, outputs)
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
    scripts = [f["path"] for f in files if f["language"] == "Python" and not f["path"].endswith(".py")]
    modules = {module_names(path): path for path in python_files}
    packages = {module_names(p) for p in python_files if p.split("/")[-1] == "__init__.py"}
    by_name = {}
    for path in python_files:
        by_name.setdefault(module_names(path)[-1:], []).append(path)
    links = set()
    for path in python_files + scripts:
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
    return [{"from": a, "to": b, "type": "import"} for a, b in sorted(links)]


def read_sources(root, files):
    """Texte des fichiers lisibles : ceux dont on a pu compter les lignes."""
    sources = {}
    for node in files:
        if is_sensitive(node["path"]):
            node["sensitive"] = True
            continue
        if node["lines"] is not None and (node["language"] or node["name"] == "go.mod" or node["name"].endswith(".genmodel")):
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
    outputs = []
    tree = drop_ignored(root, scan_tree(root, root, warnings, outputs), warnings)
    # Dans un dépôt, les dépôts imbriqués sont ses sous-modules : ils font partie du projet.
    nested = [] if (root / ".git").exists() else iter_folders(tree)
    repositories = [node["path"] for node in nested if node.get("repository")]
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
        if is_generated(node["path"], node["language"], text):
            node["generated"] = True
        elif node["language"] == "Notebook":
            node["doc"] = notebook_comment(text)
        # Un Markdown commence par un titre et un JSON n'a pas de commentaire.
        elif node["language"] not in ("Markdown", "JSON", "LaTeX"):
            node["doc"] = header_comment(text)
    annotate(files, sources)
    dependencies = find_dependencies(root, files, warnings)
    dependencies += [{"from": a, "to": b, "type": kind} for a, b, kind in find_links(sources)]
    return {
        "generator": GENERATOR,
        "name": root.name,
        "tree": tree,
        "outputs": outputs,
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
