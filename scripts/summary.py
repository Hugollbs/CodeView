"""Résume un relevé en quelques lignes par fichier : le JSON complet est trop long à lire."""

from model import choose_blocks, explain, files_of, is_generated

MAX_TEXT = 110


def summarize(data):
    users = {}
    for link in data["dependencies"]:
        users.setdefault(link["to"], set()).add(link["from"])
    files = [file for node in data["tree"] for file in files_of(node)]
    written = [file for file in files if not is_generated(file)]
    lines = [f"{data['name']} : {data['file_count']} fichiers, dont {len(written)} à expliquer "
             f"et {len(files) - len(written)} générés par un outil (expliqués d'office)."]
    lines += [f"Avertissement : {warning}" for warning in data["warnings"]]
    folders = [node for node in choose_blocks(data["tree"]) if node["type"] == "dir" and not is_generated(node)]
    if folders:
        lines += ["", "Dossiers affichés en un seul bloc :"]
        lines += [f"- {folder['path']} ({len(files_of(folder))} fichiers) : {note(folder)}" for folder in folders]
    lines += ["", "Fichiers, du plus utilisé au moins utilisé :"]
    for file in sorted(written, key=lambda f: (-len(users.get(f["path"], ())), f["path"])):
        lines.append(f"- {file['path']} ({file['lines'] or '?'} l., utilisé par {len(users.get(file['path'], ()))}) : "
                     f"{note(file)}")
    return "\n".join(lines)


def note(node):
    text = explain(node, {})[0]
    if not text:
        return "À DÉCRIRE"
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT].rsplit(" ", 1)[0] + "…"
