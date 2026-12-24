"""Lit dans le texte des fichiers leur commentaire d'en-tête et leurs liens (hors Python)."""

import posixpath
import re

MAX_DOC = 400
# La description d'un fichier est au début ; chercher plus loin coûterait cher sur un gros fichier.
HEAD_SIZE = 12_000

# Fichiers écrits en module : un chemin relatif désigne directement un autre fichier.
PATH_PATTERNS = {
    "JavaScript": r"""(?:from|import|require\()\s*\(?\s*['"]([^'"\n]+)['"]""",
    "HTML": r"""(?:src|href)=["']([^"'#?:]+)(?:[?#][^"']*)?["']""",
    "C": r"""#include\s+"([^"\n]+)\"""",
    "Nix": r"""(?<![\w.])(\.{1,2}/[\w./-]+)""",
}
PATH_PATTERNS["TypeScript"] = PATH_PATTERNS["Svelte"] = PATH_PATTERNS["JavaScript"]
PATH_PATTERNS["C++"] = PATH_PATTERNS["C"]

SUFFIXES = ("", ".ts", ".tsx", ".js", ".jsx", ".svelte", "/index.html", "/index.ts", "/index.js", "/default.nix")

# Langages où un fichier utilise un type voisin sans nommer son fichier.
TYPE_FAMILIES = {"Swift": "Swift", "Kotlin": "JVM", "Java": "JVM"}
# Sans retrait : un type imbriqué porte souvent un nom banal (State, Color) qu'on croirait voir partout.
DECLARED_TYPE = re.compile(
    r"^(?:(?:@\w+(?:\([^)\n]*\))?|[a-z]+)[ \t]+)*?"
    r"(?:(?:class|struct|enum|protocol|interface|object|actor|record|typealias)[ \t]+([A-Z]\w*)"
    # Écran Jetpack Compose. "fun Instant.x()" n'en est pas un : elle étend un type existant.
    r"|fun[ \t]+([A-Z]\w*)(?=[ \t]*\())", re.M)
PACKAGE = re.compile(r"^package[ \t]+([\w.]+)", re.M)
IMPORTED_TYPE = re.compile(r"^import[ \t]+([\w.]+)\.([A-Z]\w*)", re.M)

# Commentaire de documentation suivi, après d'éventuelles annotations, d'une déclaration de type.
TYPE_COMMENT = re.compile(
    r"^((?:///.*\n)+|/\*\*(?:(?!\*/)[\s\S])*\*/)\s*(?:@\w+(?:\([^)\n]*\))?\s*)*"
    r"(?:\w+\s+)*?(?:class|struct|enum|protocol|interface|object|actor|record|fun|func)\s", re.M)
NOT_A_DESCRIPTION = re.compile(
    r"copyright|licen[sc]e|eslint|@ts-|@generated|<copyright>|created by|shellcheck|begin-user-doc"
    r"|-\*-|pylint|noqa|go:build|^(?:import|from|let|var|const)\s", re.I)

GO_DECLARED = re.compile(r"^(?:func|type|var|const)\s+([A-Z]\w*)", re.M)
GO_IMPORT = re.compile(r'^\s*(?:import\s+)?(?:(\w+)\s+)?"([^"\n]+)"', re.M)

# Fonctions et variables visibles partout dans le module (Swift) ou le dossier (Go), sans import.
FREE_NAMES = {
    "Swift": re.compile(r"^(?:(?:@\w+|public|internal)[ \t]+)*(?:func|let|var)[ \t]+([a-z]\w{2,})", re.M),
    "Go": re.compile(r"^(?:func|type|var|const)[ \t]+(\w{3,})", re.M),
}
LOCAL_NAME = re.compile(r"\b(?:let|var|func|for|case|const|type)\s+(\w+)|\b(\w+)(?:\s*,\s*\w+)*\s*:=|\b(\w+)\s*:(?!=)")

# Un programme cite le fichier qu'il lance ou qu'il lit.
QUOTED_FILE = re.compile(r"""["']([\w./-]+\.\w+)["']""")
SHELL_FILE = re.compile(r"(?<![\w./-])((?:\$\w+/|\$\{\w+\}/)?[\w./-]+\.\w+)")

COMMENT_LINE = re.compile(r"^[ \t]*(?://|/?\*|#(?!include)).*$", re.M)
COMMENT_BLOCK = re.compile(r"^[ \t]*/\*.*?\*/|<!--.*?-->", re.M | re.S)
STRINGS_AND_COMMENTS = re.compile(r'"(?:\\.|[^"\\\n])*"|//.*|/\*[\s\S]*?\*/')


def clean_comment(raw):
    """Texte du premier paragraphe d'un commentaire, sans ses marques."""
    raw = re.sub(r"</?\w[^>\n]*>|\{@\w+\s+([^}]*)\}", r"\1", raw)
    lines = [re.sub(r"^\s*(?:/{2,}!?|/?\*+|#+|--)?\s?", "", line).strip() for line in raw.splitlines()]
    # La suite du commentaire entre en général dans les détails.
    paragraph = " ".join("\n".join(lines).strip().split("\n\n")[0].split())
    if not re.search(r"\w{2}", paragraph) or NOT_A_DESCRIPTION.search(paragraph):
        return None
    if len(paragraph) > MAX_DOC:
        paragraph = paragraph[:MAX_DOC].rsplit(" ", 1)[0] + "…"
    return paragraph


def top_comment(text):
    """Commentaire tout en haut du texte, et ce qui le suit."""
    text = re.sub(r"\A(?:\ufeff|#!.*\n|\s+|'use strict';|//\s*swift-tools-version.*\n)+", "", text)
    block = re.match(r'(?:/\*+|<!--|"""|\'\'\')(.*?)(?:\*/|-->|"""|\'\'\')', text, re.S)
    if block:
        return block.group(1), text[block.end():]
    lines = re.match(r"(?:[ \t]*(?://|#|--)(?!include).*(?:\n|\Z))*", text).group(0)
    return lines, text[len(lines):]


def header_comment(text):
    """Ce que l'auteur dit du fichier : commentaire tout en haut, sinon celui du premier type."""
    text = text[:HEAD_SIZE]
    comment, rest = top_comment(text)
    while comment:
        # "Created by" : bloc de titre écrit par Xcode, sans information.
        described = None if "created by" in comment.lower() else clean_comment(comment)
        if described:
            return described
        # Licence ou consigne pour un outil : la description vient souvent juste après.
        comment, rest = top_comment(rest)
    before_type = TYPE_COMMENT.search(text)
    return clean_comment(before_type.group(1).removesuffix("*/")) if before_type else None


def path_links(path, language, text, known):
    pattern = PATH_PATTERNS.get(language)
    if not pattern:
        return
    text = COMMENT_BLOCK.sub("", text)
    text = COMMENT_LINE.sub("", text) if language not in ("C", "C++", "HTML") else text
    folder = posixpath.dirname(path)
    # "$lib", "#lib" et "@" sont les alias habituels de src/.
    source_root = path.split("src/")[0] + "src/" if "src/" in path else ""
    for name in re.findall(pattern, text):
        if name.startswith(("$lib", "#lib")):
            base = source_root + name[1:]
        elif name.startswith("@/"):
            base = source_root + name[2:]
        elif name.startswith("/") and language == "HTML":
            # Adresse depuis la racine du site : celle du projet, sinon le dossier de la page.
            base = name[1:] if name[1:] in known else posixpath.join(folder, name[1:])
        elif name.startswith(".") or language in ("C", "C++", "HTML"):
            base = posixpath.join(folder, name)
        else:
            continue
        base = posixpath.normpath(base)
        # En TypeScript, "./x.js" peut désigner le fichier source x.ts.
        for candidate in (base, re.sub(r"\.js$", "", base)):
            target = next((candidate + s for s in SUFFIXES if candidate + s in known), None)
            if target:
                yield target
                break


def type_links(sources):
    """Un fichier qui cite un type déclaré dans un seul autre fichier en dépend."""
    owners, cleaned, packages = {}, {}, {}
    for path, (language, text) in sources.items():
        family = TYPE_FAMILIES.get(language)
        if not family:
            continue
        cleaned[path] = family, STRINGS_AND_COMMENTS.sub(" ", text)
        package = PACKAGE.search(cleaned[path][1])
        packages[path] = package.group(1) if package else ""
        for match in DECLARED_TYPE.finditer(cleaned[path][1]):
            name = match.group(1) or match.group(2)
            owners.setdefault((family, name), set()).add(path)
    for path, (family, text) in cleaned.items():
        imported = {name: package for package, name in IMPORTED_TYPE.findall(text)}
        # "@State" est une annotation du langage, pas un type du projet.
        for word in set(re.findall(r"(?<![@\w])[A-Z]\w*", text)):
            files = owners.get((family, word), ())
            # Nom déclaré à plusieurs endroits : impossible de choisir sans compiler.
            if len(files) != 1:
                continue
            owner = next(iter(files))
            # Importé d'ailleurs : c'est un homonyme venu d'une bibliothèque.
            if family == "JVM" and imported.get(word, packages[owner]) != packages[owner]:
                continue
            yield path, owner


def free_name_links(sources):
    """Relie l'usage d'une fonction ou d'une variable globale au seul fichier qui la déclare."""
    owners, cleaned = {}, {}
    for path, (language, text) in sources.items():
        if language in FREE_NAMES:
            # En Go, la visibilité sans import s'arrête au dossier.
            scope = language, posixpath.dirname(path) if language == "Go" else ""
            cleaned[path] = scope, STRINGS_AND_COMMENTS.sub(" ", text)
            for name in FREE_NAMES[language].findall(cleaned[path][1]):
                owners.setdefault((scope, name), set()).add(path)
    for path, (scope, text) in cleaned.items():
        # Un nom redéclaré ici (variable, paramètre) masque celui de l'autre fichier.
        local = {name for names in LOCAL_NAME.findall(text) for name in names if name}
        for word in set(re.findall(r"(?<![.\w])[A-Za-z]\w{2,}", text)) - local:
            files = owners.get((scope, word), ())
            if len(files) != 1:
                continue
            owner = next(iter(files))
            # En Go, un programme ne voit pas ce que déclarent les fichiers de test.
            if owner.endswith("_test.go") and not path.endswith("_test.go"):
                continue
            yield path, owner


def mention_links(sources):
    """Relie un programme Python ou Shell aux programmes du projet dont il écrit le nom."""
    by_name = {}
    for path, (language, _) in sources.items():
        if language not in ("Markdown", "JSON", "TOML", "YAML"):
            by_name.setdefault(posixpath.basename(path), []).append(path)
    for path, (language, text) in sources.items():
        pattern = {"Python": QUOTED_FILE, "Shell": SHELL_FILE}.get(language)
        if not pattern:
            continue
        for name in set(pattern.findall(COMMENT_LINE.sub("", text))):
            name = re.sub(r"^\$\{?\w+\}?/", "", name)
            exact = (posixpath.normpath(posixpath.join(posixpath.dirname(path), name)), posixpath.normpath(name))
            target = next((candidate for candidate in exact if candidate in sources), None)
            same_name = by_name.get(posixpath.basename(name), [])
            if not target and len(same_name) == 1:
                target = same_name[0]
            if target in same_name:
                yield path, target


def go_links(sources, go_modules):
    """Relie paquet.Nom au fichier du paquet qui déclare Nom. go_modules : dossier -> nom de module."""
    declared = {}
    for path, (language, text) in sources.items():
        if language == "Go":
            for name in GO_DECLARED.findall(text):
                declared[(posixpath.dirname(path), name)] = path
    for path, (language, text) in sources.items():
        if language != "Go":
            continue
        for alias, imported in GO_IMPORT.findall(text):
            for root, module in go_modules.items():
                if not imported.startswith(module + "/"):
                    continue
                folder = posixpath.join(root, imported[len(module) + 1:])
                package = alias or posixpath.basename(imported)
                for name in re.findall(rf"\b{re.escape(package)}\.([A-Z]\w*)", text):
                    if (folder, name) in declared:
                        yield path, declared[(folder, name)]


def find_links(sources):
    """sources : chemin -> (langage, texte). Renvoie des couples (de, vers) triés."""
    links = {*type_links(sources), *free_name_links(sources), *mention_links(sources)}
    for path, (language, text) in sources.items():
        links.update((path, target) for target in path_links(path, language, text, sources))
    go_modules = {}
    for path, (_, text) in sources.items():
        if posixpath.basename(path) == "go.mod":
            name = re.search(r"^module\s+(\S+)", text, re.M)
            if name:
                go_modules[posixpath.dirname(path)] = name.group(1)
    links.update(go_links(sources, go_modules))
    return sorted((a, b) for a, b in links if a != b)
