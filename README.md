# CodeView

**Un skill Claude qui explique un projet de code à quelqu'un qui ne le connaît pas : à quoi sert chaque fichier, et qui a besoin de qui.**

![Vue d'ensemble de Projet-IDM : le module « transformation » est sélectionné, les quatre modules dont il a besoin restent allumés](docs/vue-ensemble.webp)

CodeView produit une seule page HTML, à ouvrir dans un navigateur : ni serveur, ni connexion, ni dépendance.

Les captures montrent [Projet-IDM](https://github.com/Hugollbs/Projet-IDM), une suite d'outils Eclipse pour noter des épreuves : 621 fichiers, 128 401 lignes, en grande partie du code généré.

## Ce que montre la page

### Vue d'ensemble

Les fichiers et dossiers sont rangés par zones, chacun avec une phrase simple sur son utilité. Au survol d'un bloc, seuls ceux qui lui sont liés restent allumés, et le volet de droite détaille. Un clic fige la sélection.

Le code écrit par des outils est mis à part, dans une zone « Généré », pour ne pas noyer le reste.

### Code généré : par quoi, et pourquoi

Dans « Tous les fichiers », chaque fichier généré indique l'outil qui l'a produit, à quoi il sert et, quand elle est retrouvée, sa source. Dans « Liens », cliquer sur une source (un modèle, une grammaire) liste les fichiers qui en sont tirés. Les outils reconnus : Xtext, Xtend, Eclipse EMF, Gradle, Room et les gestionnaires de paquets courants. Sans indice, la page indique « outil non identifié ».

Les dossiers de compilation ou de dépendances (`bin`, `build`, `dist`, `node_modules`…) sont listés avec leur nombre de fichiers, sans détailler leur contenu.

### Liens

Chaque flèche va d'un fichier vers celui dont il a besoin, des points d'entrée (à gauche) jusqu'au socle (à droite). Sa couleur dit le type du lien, et chaque type a son bouton pour le masquer : importe, hérite ou implémente, utilise (déduit d'un nom cité), charge, lance, cite, génère, teste. Une flèche « génère » va au contraire de la source vers le fichier produit.

![Onglet Liens : les flèches qui partent du module « transformation » sont mises en évidence](docs/liens.webp)

### Tous les fichiers

L'arborescence complète, commentée.

![Onglet Tous les fichiers : le dossier « transformation » est ouvert, chaque fichier Java est expliqué](docs/tous-les-fichiers.webp)

## Installation

Il faut [Claude Code](https://claude.com/claude-code) et Python 3.

```bash
git clone https://github.com/Hugollbs/CodeView.git
```

```bash
mkdir -p ~/.claude/skills && ln -s "$PWD/CodeView" ~/.claude/skills/codeview
```

Ouvre ensuite une nouvelle session Claude Code dans ton projet et demande par exemple :

> Explique-moi à quoi servent les fichiers de ce projet.

La page est rangée à la racine du projet, sous le nom `architecture.html`. Git l'ignore par défaut, grâce à une règle locale dans `.git/info/exclude` : aucun fichier du projet n'est modifié.

## Comment ça marche

1. `scan.py` relève les faits : fichiers, liens, commentaires d'en-tête. Il en affiche un résumé court.
2. Claude lit ce résumé et les fichiers importants, puis écrit les explications.
3. `render.py` assemble la page.

Claude n'écrit donc que les textes : les liens et les fichiers viennent toujours du code.

## Utilisation sans Claude

Les explications viennent alors des commentaires d'en-tête et du rôle habituel des fichiers courants.

```bash
python3 CodeView/scripts/scan.py <projet> -o /tmp/codeview-scan.json
```

```bash
python3 CodeView/scripts/render.py /tmp/codeview-scan.json -o <projet>/architecture.html
```

Ajoute `--suivre` à la seconde commande pour que git puisse suivre la page.

## Confidentialité

- Les fichiers écartés par le `.gitignore` et les fichiers cachés, comme `.env`, ne sont pas montrés.
- Un fichier au nom sensible (`secrets`, `credentials`, `token`…) apparaît dans la page, mais son contenu n'est pas relevé.
- La page contient les noms des fichiers et leurs commentaires d'en-tête : relis-la avant de la publier.

## Limites

- **Liens détectés :** Python, JavaScript, TypeScript, Svelte, Go, C, C++, Nix, HTML, Shell, Swift, Kotlin et Java. En Swift, Kotlin et Java, ainsi qu'entre les fichiers d'un même dossier en Go, ils sont déduits des noms, donc approximatifs.
- **Code généré :** il est reconnu à la mention laissée par l'outil ou au nom de son dossier (`src-gen`, `generated`…).
- **Gros projets :** au-delà de 36 blocs, un dossier reste fermé et le volet liste ses fichiers.

## Tests

```bash
python3 -m unittest discover -s tests
```

## Licence

[MIT](LICENSE)
