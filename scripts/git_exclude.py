"""Empêche la page générée d'être suivie par git, sans toucher aux fichiers du projet."""

import re
import subprocess
from pathlib import Path

COMMENT = "# Page générée par CodeView"


def run_git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True)


def exclude_from_git(page):
    """Ajoute la page à .git/info/exclude. Renvoie un message pour l'utilisateur, ou None."""
    page = Path(page).resolve()
    try:
        top = run_git(page.parent, "rev-parse", "--show-toplevel")
        if top.returncode != 0:
            return None
        if run_git(page.parent, "ls-files", "--error-unmatch", page.name).returncode == 0:
            return (f"Attention : {page.name} est déjà suivi par git. Pour ne plus le suivre "
                    f"(le fichier reste sur le disque) : git rm --cached \"{page}\"")
        if run_git(page.parent, "check-ignore", "-q", page.name).returncode == 0:
            return None
        # --git-path trouve aussi le bon fichier dans un worktree, où .git n'est pas un dossier.
        exclude = run_git(page.parent, "rev-parse", "--git-path", "info/exclude").stdout.rstrip("\n")
        exclude = (page.parent / exclude).resolve()
        relative = page.relative_to(Path(top.stdout.rstrip("\n")).resolve()).as_posix()
        # "/" : ce fichier précis seulement. Les jokers de git dans un nom sont neutralisés.
        rule = "/" + re.sub(r"([*?\[\\])", r"\\\1", relative)
        add_rule(exclude, rule)
    except (OSError, ValueError) as error:
        return f"Attention : {page.name} n'a pas pu être écarté de git ({error})."
    return f"{page.name} est ignoré par git (règle ajoutée à {exclude})."


def add_rule(exclude, rule):
    exclude.parent.mkdir(parents=True, exist_ok=True)
    existing = exclude.read_bytes() if exclude.exists() else b""
    # Ajout à la fin : les règles de l'utilisateur ne sont pas réécrites.
    separator = "\n" if existing and not existing.endswith(b"\n") else ""
    with exclude.open("a", encoding="utf-8") as file:
        file.write(f"{separator}{COMMENT}\n{rule}\n")
