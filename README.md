# CodeView

Un skill Claude qui explique, à quelqu'un qui ne connaît pas un projet, à quoi sert chacun de ses fichiers.

Le résultat est une page HTML autonome :

- **Vue d'ensemble** : les fichiers rangés par zones, chacun avec son explication. Au survol, les fichiers liés restent allumés et le volet de droite détaille ; un clic fige.
- **Liens** : qui a besoin de qui, des points d'entrée jusqu'au socle.
- **Tous les fichiers** : l'arborescence commentée.

## Installation

Depuis le dossier du dépôt :

```bash
ln -s "$PWD" ~/.claude/skills/codeview
```

Dans une nouvelle session Claude Code, demande par exemple « explique-moi à quoi servent les fichiers de ce projet ».

## Utilisation sans Claude

Python 3 suffit, sans dépendance. Les explications viennent alors des commentaires d'en-tête et des noms de fichiers courants.

```bash
python3 scripts/scan.py <projet> -o /tmp/codeview-scan.json
```

```bash
python3 scripts/render.py /tmp/codeview-scan.json -o architecture.html
```

La page rangée dans un dépôt git en est automatiquement écartée, par une règle dans `.git/info/exclude` (locale, jamais commitée). L'option `--suivre` désactive ce comportement.

## Tests

```bash
python3 -m unittest discover -s tests
```

## Limites

- Liens détectés en Python, JavaScript, TypeScript, Svelte, Go, C, Nix, HTML, Shell, Swift, Kotlin et Java. Pour Swift, Kotlin et Java, ils sont déduits des noms, donc approximatifs.
- Le code généré est reconnu à la mention laissée par l'outil ou au nom de son dossier (`src-gen`, `generated`…).
- Les fichiers écartés par le `.gitignore` ne sont pas montrés.

## Licence

[MIT](LICENSE)
