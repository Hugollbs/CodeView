# CodeView

Un skill Claude qui met en page l'architecture d'un projet de code dans une page HTML autonome : schéma des dépendances et arborescence commentée.

## Installation

Depuis le dossier du dépôt :

```bash
ln -s "$PWD" ~/.claude/skills/codeview
```

Dans une nouvelle session Claude Code, demande par exemple « montre-moi l'architecture de ce projet ».

## Utilisation sans Claude

Python 3 suffit, sans dépendance.

```bash
python3 scripts/scan.py <projet> -o /tmp/codeview-scan.json
```

```bash
python3 scripts/render.py /tmp/codeview-scan.json -o architecture.html
```

## Tests

```bash
python3 -m unittest discover -s tests
```

## Limites

- Seuls les imports Python sont analysés, et pas ceux qui dépendent d'une modification de `sys.path`.
- Le `.gitignore` du projet analysé n'est pas lu.
