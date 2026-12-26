#!/usr/bin/env python3
"""Met en page le JSON de scan.py dans une page HTML autonome."""

import argparse
import json
import sys
from html import escape
from pathlib import Path

from git_exclude import exclude_from_git
from model import build_model, choose_blocks, explain, files_of
from scan import GENERATOR, PAGE_HEADER, is_page, write_output

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def render_tree(nodes, notes, depth=0):
    items = []
    for node in nodes:
        note, source = explain(node, notes)
        origin = node.get("origin")
        # Sans texte de Claude, l'explication d'un fichier généré est déjà son origine.
        if origin and source != "claude":
            note = ""
        note_html = f"<span class='note'>{escape(note)}</span>" if note else ""
        note_html += origin_note(node)
        if node["type"] == "dir":
            opened = " open" if depth == 0 else ""
            items.append(
                f"<li><details{opened}><summary>{escape(node['name'])}/{note_html}</summary>"
                f"{render_tree(node['children'], notes, depth + 1)}</details></li>"
            )
        else:
            items.append(f"<li>{escape(node['name'])}{note_html}</li>")
    return "<ul>" + "".join(items) + "</ul>"


def origin_note(node):
    """Qui a produit un fichier ou un dossier de sortie, et pourquoi."""
    if "origin" in node:
        origin = node["origin"]
        source = f" Source : {origin['source']}." if "source" in origin else ""
        text = f"Généré par {origin['tool']}. {origin['why']}{source}"
    else:
        return ""
    return f"<span class='made'>{escape(text)}</span>"


def render_outputs(outputs):
    """Dossiers que la compilation ou l'installation remplit : une ligne chacun, sans leur contenu."""
    items = "".join(
        f"<li>{escape(o['path'])}/<span class='made'>Rempli par {escape(o['output']['by'])} : "
        f"{o['output']['files']} fichiers, non détaillés. Ils se recréent au besoin.</span></li>"
        for o in outputs)
    return f"<h3>Dossiers de sortie</h3><ul>{items}</ul>" if items else ""


def all_paths(nodes):
    for node in nodes:
        yield node["path"]
        yield from all_paths(node.get("children", []))


def total_lines(nodes):
    return sum(total_lines(n["children"]) if n["type"] == "dir" else n["lines"] or 0
               for n in nodes)


def check_notes(notes):
    if not isinstance(notes, dict) or set(notes) - {"summary", "paths"}:
        raise ValueError("Descriptions : un objet avec les seules clés summary et paths est attendu.")
    paths = notes.get("paths", {})
    if not isinstance(notes.get("summary", ""), str):
        raise ValueError("Descriptions : summary doit être un texte.")
    if not isinstance(paths, dict) or not all(isinstance(v, str) for v in paths.values()):
        raise ValueError("Descriptions : paths doit associer un texte à chaque chemin.")


def render(data, notes=None):
    notes = {} if notes is None else notes
    check_notes(notes)
    if not isinstance(data, dict) or data.get("generator") != GENERATOR:
        raise ValueError("Ce JSON n'a pas été produit par scan.py.")
    descriptions = notes.get("paths", {})
    unknown = sorted(set(descriptions) - set(all_paths(data["tree"])))
    if unknown:
        raise ValueError("Descriptions de chemins absents du projet : " + ", ".join(unknown))
    model = build_model(data, descriptions)
    model.update(name=data["name"], summary=notes.get("summary", ""))
    # "<" échappé : un nom de fichier ne doit pas pouvoir fermer la balise script.
    model_json = json.dumps(model, ensure_ascii=False).replace("<", "\\u003c")
    name = escape(data["name"])
    languages = ", ".join(f"{escape(k)} ({v})" for k, v in
                          sorted(data["languages"].items(), key=lambda item: -item[1]))
    warnings = "".join(f"<li>{escape(w)}</li>" for w in data["warnings"])
    warnings = f"<h3>Avertissements du relevé</h3><ul>{warnings}</ul>" if warnings else ""
    tree = render_tree(data["tree"], descriptions) if data["tree"] else "<p>Projet vide.</p>"
    tree += render_outputs(data.get("outputs", []))
    css = (ASSETS / "page.css").read_text(encoding="utf-8")
    script = (ASSETS / "page.js").read_text(encoding="utf-8")
    return PAGE_HEADER + f"""<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} : architecture</title>
<style>{css}</style>
</head>
<body>
<header>
<h1>{name}</h1>
<div class="tabs" role="tablist">
<button type="button" role="tab" data-tab="overview">Vue d'ensemble</button>
<button type="button" role="tab" data-tab="links">Liens</button>
<button type="button" role="tab" data-tab="tree">Tous les fichiers</button>
</div>
</header>
<main>
<section id="overview"></section>
<section id="links" hidden>
<div class="filters">
<button type="button" data-kind="code" class="code" aria-pressed="true"><i></i>Programme</button>
<button type="button" data-kind="test" class="test" aria-pressed="false"><i></i>Tests</button>
</div>
<div id="graph" class="graph"></div>
</section>
<section id="tree" hidden>{tree}{warnings}</section>
<aside id="panel" aria-live="polite"></aside>
</main>
<footer><span>{data['file_count']} fichiers · {total_lines(data['tree'])} lignes</span><span>{languages}</span></footer>
<script type="application/json" id="data">{model_json}</script>
<script>{script}</script>
</body>
</html>
"""


def undescribed(data, descriptions):
    """Fichiers et blocs-dossiers affichés sans aucune explication : ce qu'il reste à décrire."""
    folders = [node for node in choose_blocks(data["tree"]) if node["type"] == "dir"]
    # Un fichier généré reçoit une explication d'office : inutile de le réclamer.
    files = [file for node in data["tree"] for file in files_of(node)]
    return [node["path"] for node in folders + files if not explain(node, descriptions)[0]]


def write_page(path, page):
    write_output(path, page, is_page)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scan", help="fichier JSON produit par scan.py")
    parser.add_argument("-d", "--descriptions", help="fichier JSON des descriptions")
    parser.add_argument("-o", "--output", required=True, help="page HTML à écrire")
    parser.add_argument("--suivre", action="store_true", help="laisser git suivre la page (ignorée par défaut)")
    args = parser.parse_args(argv)
    try:
        data = json.loads(Path(args.scan).read_text(encoding="utf-8"))
        notes = None
        if args.descriptions:
            notes = json.loads(Path(args.descriptions).read_text(encoding="utf-8"))
        write_page(args.output, render(data, notes))
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    except RecursionError:
        sys.exit("Dossiers trop imbriqués pour être affichés.")
    print(args.output)
    if not args.suivre:
        message = exclude_from_git(args.output)
        if message:
            print(message)
    missing = undescribed(data, (notes or {}).get("paths", {}))
    if missing:
        print(f"{len(missing)} éléments sans explication :", *missing, sep="\n  ")


if __name__ == "__main__":
    main()
