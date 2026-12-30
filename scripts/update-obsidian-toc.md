# Mettre à jour le sommaire d’une note Obsidian

`update-obsidian-toc.py` traite une seule note Markdown en UTF-8. Il utilise
BitDownToc pour générer le sommaire et crée des liens internes Obsidian.
Le programme modifie uniquement la ligne `[TOC]` ou le sommaire qu’il a
produit. Il préserve à l’octet près le YAML et tout le texte extérieur.

## Préparer l’environnement

Depuis la racine du dépôt, activez l’environnement virtuel Python 3.10
ou ultérieur du dépôt (`.venv`). Les commandes ci-dessous utilisent
PowerShell sous Windows. Adaptez les chemins à votre installation.

1. Installez PyYAML dans l’environnement Python actif pour lire les propriétés
   de la note. L’initialiseur du coffre n’a pas besoin de cette dépendance.

   ```powershell
   python -m pip install PyYAML==6.0.3
   ```

2. Téléchargez `bitdowntoc_windows.exe` depuis la
   [publication officielle de BitDownToc 2.3.2](https://github.com/derlin/bitdowntoc/releases/tag/v2.3.2).
   Ajoutez son dossier au `PATH` ou fournissez le chemin de l’exécutable
   avec `--bitdowntoc-path`. Si le chemin fourni est incorrect, le programme
   s’arrête sans chercher d’autre exécutable dans le `PATH`.

## Préparer la note

Ajoutez `toc: true` à la racine de l’en-tête YAML et placez `[TOC]` seul
sur une ligne à l’endroit voulu. Pour tester, enregistrez cette note dans
`C:\Vault de test\Guide.md`.

```markdown
---
toc: true
---

# Guide de déploiement

[TOC]

## Préparation

### Installation

#### Vérification du chemin
```

Seul le booléen vrai active la génération. Une clé absente, `toc: false`,
`toc: "true"`, `toc: yes` ou `toc: 1` laisse la note intacte et n’entraîne
aucun appel à BitDownToc. Un en-tête YAML mal formé ou une clé en double
bloque le traitement.

Après les arguments, le programme vérifie l’accès au binaire, puis les
droits de lecture et d’écriture sur la note, avant de lire `toc`. Ces
contrôles s’appliquent aussi en simulation et aux notes désactivées.

## Prévisualiser le changement

Si BitDownToc figure dans le `PATH`, ouvrez PowerShell à la racine du dépôt
`obsidian-tools`. Pour prévisualiser le sommaire d’une note du coffre sans
modifier le fichier, lancez cette commande.

```powershell
python scripts/update-obsidian-toc.py --dry-run "G:\Mon Drive\obsidian-vault\Ma note.md"
```

Remplacez `Ma note.md` par le chemin de la note depuis la racine du coffre.
Gardez le chemin entier entre guillemets à cause de l’espace dans `Mon Drive`.

Pour la note de test préparée plus haut, utilisez le chemin suivant.

```powershell
python scripts/update-obsidian-toc.py --dry-run "C:\Vault de test\Guide.md"
```

Pour choisir l’exécutable, précisez son chemin absolu.

```powershell
$binaire = "C:\Outils\bitdowntoc_windows.exe"
python scripts/update-obsidian-toc.py --dry-run --bitdowntoc-path $binaire "C:\Vault de test\Guide.md"
```

En cas de modification prévue, `Would update` accompagne les différences
limitées au sommaire. Pour la note d’exemple, les deux entrées attendues
entre les commentaires de BitDownToc sont les suivantes.

```markdown
- [[#Préparation]]
  - [[#Installation]]
```

La simulation exécute les contrôles et la génération sans écrire de
fichier. Un verrou ou une modification concurrente peut encore empêcher
l’écriture lors de l’exécution réelle.

## Appliquer et vérifier

Retirez `--dry-run` de la commande vérifiée. Avec BitDownToc dans le `PATH`,
utilisez la commande suivante.

```powershell
python scripts/update-obsidian-toc.py "C:\Vault de test\Guide.md"
```

En cas d’écriture avec des privilèges élevés, confirmez avec `Y` majuscule.
Toute autre réponse ou l’absence de terminal interactif empêche l’écriture.

Après `Updated`, ouvrez la note dans Obsidian et vérifiez les deux liens.
Conservez les commentaires qui délimitent le sommaire. Relancez la commande
après avoir modifié les titres. Si le sommaire est déjà à jour, `No change`
indique que la note n’a pas été réécrite.

## Titres et cas particuliers

Seuls les titres Markdown ATX `##` et `###` placés après le sommaire y
figurent. Le programme utilise leur texte visible comme libellé et conserve
la mise en forme des titres dans la note.

Pour `### Installation de **Docker**`, le sommaire affiche « Installation
de Docker ». Si le titre contient un lien, sa destination peut aussi faire
partie du chemin qu’Obsidian utilise pour trouver la section. Ainsi,
`### [Guide](guide.md)` donne `[[#Guide guide.md|Guide]]`.

Si deux sous-sections « Installation » dépendent de sections différentes,
le lien précise la section parente, comme dans `[[#Windows#Installation|Installation]]`.
En cas d’ambiguïté, renommez les titres concernés avant de relancer la commande.

| Situation | Résultat |
| --- | --- |
| Aucun emplacement | Avertissement. La note ne change pas. |
| Aucun titre admissible après l’emplacement | Avertissement. Le programme rétablit ou conserve `[TOC]`. |
| Délimiteur manquant, plusieurs emplacements ou lien incertain | Erreur. La note ne change pas. |
| Échec de BitDownToc | Erreur. Le programme conserve le sommaire précédent. |

## Aide et diagnostics

L’aide et la version fonctionnent sans note, sans PyYAML et sans BitDownToc.

```powershell
python scripts/update-obsidian-toc.py --help
python scripts/update-obsidian-toc.py --version
```

`-h` équivaut à `--help`. L’aide est prioritaire sur `--version`.
Les résultats et la simulation sont envoyés sur `stdout`. Les erreurs et
avertissements vont sur `stderr`. Ajoutez `-v` ou `--verbose` pour y afficher
aussi les diagnostics `DEBUG`. Les messages du programme sont en anglais.

| Code de sortie | Signification |
| ---: | --- |
| `0` | Réussite, simulation réussie, note ignorée ou avertissement non bloquant. |
| `1` | Échec lié aux accès, aux dépendances, au contenu, à la génération, à la confirmation ou à l’écriture. |
| `2` | Arguments invalides. Consultez l’aide avec `-h`. |
