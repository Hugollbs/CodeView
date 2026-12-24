"""Transforme le relevé de scan.py en zones, blocs et liens prêts à afficher."""

import posixpath
import re

# Au-delà, un bloc représente un dossier entier plutôt qu'un fichier.
MAX_BLOCKS = 36
MAX_LISTED_FILES = 40
MAX_ZONES = 8

KNOWN_FILES = {
    "README.md": "Présentation du projet : à lire en premier.",
    "LICENSE": "Conditions dans lesquelles on peut réutiliser le code.",
    "CLAUDE.md": "Consignes données à l'assistant Claude pour travailler sur ce projet.",
    "JOURNAL.md": "Historique des changements, tâche par tâche.",
    "SKILL.md": "Mode d'emploi d'un skill, lu par Claude.",
    "package.json": "Fiche d'identité du projet JavaScript : bibliothèques nécessaires et commandes.",
    "tsconfig.json": "Réglages du langage TypeScript.",
    "vite.config.ts": "Réglages de l'outil qui assemble le site.",
    "requirements.txt": "Liste des bibliothèques Python à installer.",
    "pyproject.toml": "Fiche d'identité du projet Python : nom, version, bibliothèques.",
    "Package.swift": "Fiche d'identité du projet Swift : modules et bibliothèques.",
    "go.mod": "Fiche d'identité du projet Go : nom et bibliothèques.",
    "build.gradle.kts": "Recette de fabrication de l'application Android.",
    "settings.gradle.kts": "Liste des modules que l'outil Gradle doit fabriquer.",
    "libs.versions.toml": "Versions des bibliothèques utilisées par l'application Android.",
    "docker-compose.yml": "Services à lancer autour du programme, par exemple la base de données.",
    "flake.nix": "Recette Nix pour fabriquer le programme de façon reproductible.",
}
KNOWN_FOLDERS = {
    "tests": "Vérifications automatiques que le programme fonctionne comme prévu.",
    "docs": "Documentation et images de présentation.",
    "scripts": "Petits programmes d'aide, lancés à la main.",
}
# Écrits par des outils : ils n'apprennent rien à un lecteur extérieur.
LOCK_FILES = {"package-lock.json", "go.sum", "flake.lock", "uv.lock", "yarn.lock"}

# Noms de dossiers qui ne disent rien sans leur parent.
VAGUE_FOLDERS = {"src", "src-gen", "xtend-gen", "main", "java", "app", "lib"}

TEST_NAME = re.compile(r"^test_|_test\.\w+$|\.(?:test|spec)\.\w+$|Tests?\.\w+$|^tests\.\w+$")
TEST_FOLDER = re.compile(r"^(?:tests?|__tests__|e2e|androidTest)$|Tests$|\.tests$", re.I)

ROLES = {
    "entry": ("Points d'entrée", "Là où tout commence : aucun autre fichier du projet ne les utilise, "
                                 "ce sont eux qui font appel aux autres."),
    "high": ("Assemblage", "Fichiers qui combinent plusieurs autres pour former les fonctions du programme."),
    "core": ("Cœur", "Fichiers intermédiaires : ils s'appuient sur le socle et servent à l'assemblage."),
    "base": ("Socle", "Les fondations : beaucoup s'en servent, et ils n'ont besoin d'aucun autre fichier du projet."),
    "test": ("Tests", "Vérifications automatiques que le programme fonctionne comme prévu."),
    "alone": ("À part", "Documentation, réglages et fichiers sans lien détecté avec les autres."),
}


def is_test(path):
    *folders, name = path.split("/")
    return bool(TEST_NAME.search(name)) or any(TEST_FOLDER.search(part) for part in folders + [name])


def explain(node, descriptions):
    """Texte et provenance : ce que Claude a écrit, sinon l'en-tête du fichier, sinon l'usage courant."""
    if node["path"] in descriptions:
        return descriptions[node["path"]], "claude"
    if node.get("doc"):
        return node["doc"], "header"
    known = KNOWN_FILES.get(node["name"]) if node["type"] == "file" else KNOWN_FOLDERS.get(node["name"].lower())
    return (known, "known") if known else ("", "none")


def files_of(node):
    if node["type"] == "file":
        shown = (node["language"] or node["name"] in KNOWN_FILES) and node["name"] not in LOCK_FILES
        return [node] if shown else []
    return [file for child in node["children"] for file in files_of(child)]


def shown_children(folder):
    """Contenu affichable d'un dossier, en sautant les dossiers qui n'en contiennent qu'un autre."""
    children = [node for node in folder["children"] if files_of(node)]
    if len(children) == 1 and children[0]["type"] == "dir":
        return shown_children(children[0])
    return children


def choose_blocks(tree):
    """Ouvre les dossiers les plus fournis tant que le schéma reste lisible."""
    blocks = [node for node in tree if files_of(node)]
    closed = set()
    while True:
        folders = [n for n in blocks if n["type"] == "dir" and n["path"] not in closed]
        if not folders:
            return blocks
        biggest = max(folders, key=lambda n: len(files_of(n)))
        children = shown_children(biggest)
        if len(blocks) - 1 + len(children) > MAX_BLOCKS:
            closed.add(biggest["path"])
            continue
        place = blocks.index(biggest)
        blocks[place:place + 1] = children


def block_links(blocks, dependencies):
    """Liens entre blocs : ceux des fichiers qu'ils contiennent, sans doublon."""
    owner = {file["path"]: block["path"] for block in blocks for file in files_of(block)}
    links = {(owner.get(d["from"]), owner.get(d["to"])) for d in dependencies}
    return sorted((a, b) for a, b in links if a and b and a != b)


def levels(nodes, links):
    """Rang de chaque nœud, des appelants vers les appelés (tri topologique par niveaux)."""
    remaining, rank, level = set(nodes), {}, 0
    while remaining:
        incoming = {node: 0 for node in remaining}
        for source, target in links:
            if source in remaining and target in remaining:
                incoming[target] += 1
        ready = [node for node in remaining if incoming[node] == 0]
        # Un cycle bloque le tri : on l'ouvre au nœud le moins sollicité.
        ready = ready or [min(remaining, key=lambda node: (incoming[node], node))]
        for node in ready:
            rank[node] = level
        remaining.difference_update(ready)
        level += 1
    return rank


def assign_roles(blocks, links):
    """Rôle d'un bloc d'après ses liens ; ceux des tests ne comptent pas."""
    tests = {b["path"] for b in blocks if is_test(b["path"])}
    linked = {path for link in links for path in link}
    code = [b["path"] for b in blocks if b["path"] in linked and b["path"] not in tests]
    inner = [(a, b) for a, b in links if a not in tests and b not in tests]
    sources, targets = {a for a, _ in inner}, {b for _, b in inner}
    rank = levels(code, inner)
    middle = [rank[p] for p in code if p in sources and p in targets]
    half = (min(middle) + max(middle)) / 2 if middle else 0
    roles = {}
    for block in blocks:
        path = block["path"]
        if path in tests:
            roles[path] = "test"
        elif path not in linked:
            roles[path] = "alone"
        elif path not in targets:
            # Appelé par les seuls tests et n'appelant rien : une brique de base, pas un départ.
            roles[path] = "entry" if path in sources else "base"
        elif path not in sources:
            roles[path] = "base"
        else:
            roles[path] = "high" if rank[path] < half else "core"
    return roles


def icon_of(node, role):
    if role == "test":
        return "test"
    if node["type"] == "dir":
        return "folder"
    language = node["language"]
    if language in ("HTML", "CSS", "Svelte"):
        return "web"
    if language in ("JSON", "YAML", "TOML", "SQL"):
        return "data"
    return "doc" if language in (None, "Markdown") else "code"


def describe_block(node, role, descriptions):
    text, origin = explain(node, descriptions)
    files = files_of(node)
    lines = sum(file["lines"] or 0 for file in files)
    vague = node["type"] == "dir" and node["name"] in VAGUE_FOLDERS
    name = "/".join(node["path"].split("/")[-2:]) if vague else node["name"]
    block = {"id": node["path"], "name": name, "role": role, "icon": icon_of(node, role),
             "text": text, "origin": origin, "lines": lines, "language": node.get("language")}
    if node["type"] == "dir":
        block["fileCount"] = len(files)
        block["files"] = [
            {"name": posixpath.relpath(file["path"], node["path"]), "text": explain(file, descriptions)[0]}
            for file in files[:MAX_LISTED_FILES]
        ]
    return block


def group_by_folder(blocks):
    """Dossier -> blocs. Un dossier presque vide rejoint son parent, pour garder peu de zones."""
    zones = {}
    for block in blocks:
        zones.setdefault(posixpath.dirname(block["path"]), []).append(block["path"])
    while True:
        smallest = min((z for z in zones if z), key=lambda z: (len(zones[z]), -z.count("/")), default=None)
        if smallest is None or (len(zones[smallest]) > 1 and len(zones) <= MAX_ZONES):
            return zones
        zones.setdefault(posixpath.dirname(smallest), []).extend(zones.pop(smallest))


def folder_zones(blocks, folders, descriptions):
    zones = group_by_folder(blocks)
    result = []
    for parent, ids in zones.items():
        text = explain(folders[parent], descriptions)[0] if parent else "Éléments placés à la racine du projet, ou seuls dans leur dossier."
        title = "/".join(parent.split("/")[-2:]) if parent else "Racine"
        if all(is_test(path) for path in ids):
            title, text = ROLES["test"][0], text or ROLES["test"][1]
        result.append({"id": "zone:" + parent, "title": title, "path": parent,
                       "text": text or f"Dossier {parent}.", "blocks": ids})
    return result


def role_zones(roles):
    zones = []
    for role, (title, text) in ROLES.items():
        ids = [path for path, value in roles.items() if value == role]
        if ids:
            zones.append({"id": "zone:" + role, "title": title, "path": "", "text": text, "blocks": ids})
    return zones


def all_folders(nodes):
    for node in nodes:
        if node["type"] == "dir":
            yield node
            yield from all_folders(node["children"])


def build_model(data, descriptions):
    nodes = choose_blocks(data["tree"])
    links = block_links(nodes, data["dependencies"])
    roles = assign_roles(nodes, links)
    folders = {folder["path"]: folder for folder in all_folders(data["tree"])}
    zones = folder_zones(nodes, folders, descriptions)
    # Presque tout dans un même dossier : le rangement par dossier n'expliquerait rien.
    if links and max(len(zone["blocks"]) for zone in zones) > len(nodes) / 2:
        zones = role_zones(roles)
    return {
        "zones": zones,
        "blocks": [describe_block(node, roles[node["path"]], descriptions) for node in nodes],
        "links": [{"from": a, "to": b, "kind": "test" if roles[a] == "test" else "code"} for a, b in links],
        "roles": [{"id": role, "title": title} for role, (title, _) in ROLES.items() if role != "alone"],
    }
