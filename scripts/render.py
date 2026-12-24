#!/usr/bin/env python3
"""Met en page le JSON de scan.py dans une page HTML autonome."""

import argparse
import json
import sys
from html import escape
from pathlib import Path

from scan import GENERATOR, PAGE_HEADER, is_page, write_output

MAX_FILE_NODES = 30
BOX_WIDTH, BOX_HEIGHT = 180, 48
COLUMN_GAP, ROW_GAP, MARGIN = 60, 18, 10
# Creux d'une flèche qui saute des colonnes, pour passer sous les boîtes.
DETOUR = 56
MAX_LABEL = 23

CSS = """
:root { --bg: #fbfaf8; --card: #fff; --text: #1d1d1f; --muted: #6b6b70;
  --line: #e3e0da; --accent: #3b5bdb; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #16171a; --card: #1f2125; --text: #ececee; --muted: #9a9ca3;
    --line: #32343a; --accent: #8ea2ff; }
}
body { margin: 0 auto; max-width: 960px; padding: 32px 20px; background: var(--bg);
  color: var(--text); font: 15px/1.55 system-ui, sans-serif; }
h1 { margin: 0 0 4px; } h2 { margin-top: 36px; font-size: 18px; }
.stats, .note, .meta { color: var(--muted); }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 10px;
  padding: 16px; overflow-x: auto; }
ul { list-style: none; margin: 0; padding-left: 18px; }
.card > ul { padding-left: 0; }
summary { cursor: pointer; font-weight: 600; }
.file { font-family: ui-monospace, monospace; font-size: 13px; }
.meta { font-size: 12px; margin-left: 8px; }
.note { margin-left: 8px; }
svg rect { fill: var(--card); stroke: var(--line); }
svg text { fill: var(--text); font-size: 13px; }
svg text.sub { fill: var(--muted); font-size: 11px; }
svg path.link { fill: none; stroke: var(--accent); stroke-width: 1.5; }
svg path.cycle { stroke-dasharray: 5 4; }
svg marker path { fill: var(--accent); }
"""


def graph_of(data):
    """Nœuds et arêtes du schéma ; par dossier quand il y aurait trop de fichiers."""
    edges = [(d["from"], d["to"]) for d in data["dependencies"]]
    nodes = sorted({path for edge in edges for path in edge})
    if len(nodes) <= MAX_FILE_NODES:
        return nodes, edges

    def folder(path):
        return path.rsplit("/", 1)[0] if "/" in path else "."

    grouped = sorted({(folder(a), folder(b)) for a, b in edges if folder(a) != folder(b)})
    if not grouped:
        # Tout est dans un même dossier : un grand schéma vaut mieux qu'un schéma vide.
        return nodes, edges
    return sorted({name for edge in grouped for name in edge}), grouped


def back_edges(nodes, edges):
    """Arêtes qui referment un cycle, trouvées par un parcours en profondeur."""
    found, state = set(), {}

    def visit(node):
        state[node] = "open"
        for source, target in edges:
            if source != node:
                continue
            if state.get(target) == "open":
                found.add((source, target))
            elif target not in state:
                visit(target)
        state[node] = "done"

    for node in nodes:
        if node not in state:
            visit(node)
    return found


def layers(nodes, edges):
    """Colonne de chaque nœud : plus long chemin depuis un nœud que personne n'importe."""
    cycles = back_edges(nodes, edges)
    forward = [edge for edge in edges if edge not in cycles]
    column = {node: 0 for node in nodes}
    # Sans cycle, les colonnes sont stables après au plus len(nodes) passes.
    for _ in nodes:
        for source, target in forward:
            column[target] = max(column[target], column[source] + 1)
    return column, cycles


def shorten(label):
    return label if len(label) <= MAX_LABEL else label[: MAX_LABEL - 1] + "…"


def render_graph(data):
    nodes, edges = graph_of(data)
    if not edges:
        return "<p class='note'>Aucune dépendance détectée (seuls les imports Python sont analysés).</p>"
    column, cycles = layers(nodes, edges)
    rows, position = {}, {}
    for node in nodes:
        row = rows.get(column[node], 0)
        rows[column[node]] = row + 1
        position[node] = (MARGIN + column[node] * (BOX_WIDTH + COLUMN_GAP),
                          MARGIN + row * (BOX_HEIGHT + ROW_GAP))
    width = 2 * MARGIN + (max(rows) + 1) * (BOX_WIDTH + COLUMN_GAP) - COLUMN_GAP
    height = 2 * MARGIN + max(rows.values()) * (BOX_HEIGHT + ROW_GAP) - ROW_GAP + DETOUR
    parts = [
        f"<svg width='{width}' height='{height}' viewBox='0 0 {width} {height}' "
        "role='img' aria-label='Schéma des dépendances'>",
        "<defs><marker id='arrow' viewBox='0 0 8 8' refX='8' refY='4' markerWidth='8' "
        "markerHeight='8' orient='auto'><path d='M0 0L8 4L0 8z'/></marker></defs>",
    ]
    for source, target in edges:
        x1, y1 = position[source][0] + BOX_WIDTH, position[source][1] + BOX_HEIGHT / 2
        x2, y2 = position[target][0], position[target][1] + BOX_HEIGHT / 2
        bend = COLUMN_GAP / 2
        kind = "link cycle" if (source, target) in cycles else "link"
        sag = DETOUR if column[target] - column[source] > 1 else 0
        parts.append(f"<path class='{kind}' marker-end='url(#arrow)' "
                     f"d='M{x1} {y1}C{x1 + bend} {y1 + sag} {x2 - bend} {y2 + sag} {x2} {y2}'/>")
    for node in nodes:
        x, y = position[node]
        folder, _, name = node.rpartition("/")
        parts.append(
            f"<g><title>{escape(node)}</title>"
            f"<rect x='{x}' y='{y}' width='{BOX_WIDTH}' height='{BOX_HEIGHT}' rx='8'/>"
            f"<text x='{x + 12}' y='{y + 21}'>{escape(shorten(name))}</text>"
            f"<text class='sub' x='{x + 12}' y='{y + 37}'>{escape(shorten(folder or '.'))}</text></g>"
        )
    parts.append("</svg>")
    return "".join(parts)


def render_tree(nodes, notes, depth=0):
    items = []
    for node in nodes:
        note = notes.get(node["path"])
        note_html = f"<span class='note'>{escape(note)}</span>" if note else ""
        if node["type"] == "dir":
            opened = " open" if depth == 0 else ""
            items.append(
                f"<li><details{opened}><summary>{escape(node['name'])}/{note_html}</summary>"
                f"{render_tree(node['children'], notes, depth + 1)}</details></li>"
            )
        else:
            meta = f"<span class='meta'>{node['lines']} l.</span>" if node["lines"] is not None else ""
            items.append(f"<li><span class='file'>{escape(node['name'])}</span>{meta}{note_html}</li>")
    return "<ul>" + "".join(items) + "</ul>"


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
    name = escape(data["name"])
    languages = ", ".join(f"{escape(k)} ({v})" for k, v in
                          sorted(data["languages"].items(), key=lambda item: -item[1]))
    summary = f"<p>{escape(notes['summary'])}</p>" if notes.get("summary") else ""
    links = "".join(f"<li class='file'>{escape(d['from'])} → {escape(d['to'])}</li>"
                    for d in data["dependencies"])
    links = f"<h2>Imports</h2><div class='card'><ul>{links}</ul></div>" if links else ""
    warnings = "".join(f"<li>{escape(w)}</li>" for w in data["warnings"])
    warnings = f"<h2>Avertissements</h2><div class='card'><ul>{warnings}</ul></div>" if warnings else ""
    tree = render_tree(data["tree"], descriptions) if data["tree"] else "<p class='note'>Projet vide.</p>"
    return PAGE_HEADER + f"""<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} : architecture</title>
<style>{CSS}</style>
</head>
<body>
<h1>{name}</h1>
<div class="stats">{data['file_count']} fichiers · {total_lines(data['tree'])} lignes · {languages or 'aucun langage reconnu'}</div>
{summary}
<h2>Dépendances</h2>
<div class="card">{render_graph(data)}</div>
<h2>Arborescence</h2>
<div class="card">{tree}</div>
{links}
{warnings}
</body>
</html>
"""


def write_page(path, page):
    write_output(path, page, is_page)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scan", help="fichier JSON produit par scan.py")
    parser.add_argument("-d", "--descriptions", help="fichier JSON des descriptions")
    parser.add_argument("-o", "--output", required=True, help="page HTML à écrire")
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
        sys.exit("Projet trop profond ou chaîne d'imports trop longue pour être dessiné.")
    print(args.output)


if __name__ == "__main__":
    main()
