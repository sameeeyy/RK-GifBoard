# RK GifBoard

[![CI](https://github.com/sameeeyy/RK-GifBoard/actions/workflows/ci.yml/badge.svg)](https://github.com/sameeeyy/RK-GifBoard/actions/workflows/ci.yml)

Créez et envoyez des images et des animations sur l'écran du clavier **Royal Kludge RK S98** (version française, branché en USB).

RK GifBoard remplace la partie « écran » du logiciel RK. Les touches, les macros et l'éclairage restent dans le logiciel RK.

Projet indépendant, sans lien avec Royal Kludge.

## Installer

Il faut Windows, [Python 3.13](https://www.python.org/downloads/) ou plus récent, et Git.

```powershell
git clone https://github.com/sameeeyy/RK-GifBoard.git
cd RK-GifBoard
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m rk_gifboard
```

Pour obtenir un programme Windows qui s'ouvre sans Python :

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

Il est créé dans `dist\RK GifBoard\RK GifBoard.exe`. Il a besoin de tout le dossier `RK GifBoard` : si vous le déplacez, déplacez le dossier entier.

## Utiliser

1. Branchez le clavier avec son câble USB et fermez le logiciel RK.
2. Ouvrez une image, un GIF ou une vidéo, ou choisissez un thème.
3. Réglez le cadrage, le début et la fin, le texte et les couleurs.
4. Cliquez sur « Envoyer au clavier » et laissez le câble branché jusqu'à la fin.

Rien n'est envoyé au clavier sans un clic de votre part.

## Les pages

- **Éditeur** : l'aperçu montre les couleurs et la vitesse prévues sur le clavier. Glissez les poignées orange de la pellicule pour choisir le début et la fin.
- **Thèmes** : quatre animations dont vous choisissez les couleurs et le texte.
- **GIF en ligne** : recherche sur GIPHY ou KLIPY. Il faut une clé gratuite, à créer sur leur site puis à coller dans les réglages. Elle est gardée dans le Gestionnaire d'identification de Windows.
- **Bibliothèque** : vos animations gardées, prêtes à être rouvertes. Un GIF en ligne y est gardé sous forme de lien, car les services interdisent d'en garder une copie.

## Les limites du clavier

| Limite | Valeur |
|---|---|
| Taille de l'écran | 320 × 172 pixels |
| Nombre d'images | 60 au maximum |
| Vitesse | 5 images par seconde environ |
| Durée d'envoi | environ 13 secondes par image, donc 13 minutes pour 60 |
| Liaison | câble USB seulement |

- Pendant un envoi, la molette du clavier ne répond pas.
- L'animation déjà présente sur le clavier est remplacée. Elle ne peut pas être relue.
- Chaque envoi use probablement un peu la mémoire du clavier. Évitez les envois inutiles.
- Le risque est faible, mais pas nul. RK GifBoard ne touche jamais au firmware.
- On ne sait pas encore ce que l'écran affiche après un envoi annulé.

## Où sont mes données ?

Dans `%LOCALAPPDATA%\RK GifBoard` : bibliothèque, réglages, compteur d'envois et journal des erreurs. La clé de recherche n'y est jamais écrite.

Le programme s'appelait RK Studio. Au premier lancement, RK GifBoard copie les données de `%LOCALAPPDATA%\RK Studio` et retrouve votre clé. L'ancien dossier n'est pas modifié : vous pouvez le supprimer ensuite.

## Pour développer

Après l'installation ci-dessus :

```powershell
.\.venv\Scripts\python.exe -m pytest -n 4
.\.venv\Scripts\python.exe -m pre_commit run --all-files
.\.venv\Scripts\python.exe -m rk_gifboard --simulation
```

- `pre_commit` vérifie le style et la sécurité du code avec Ruff, et cherche les secrets avec detect-secrets. `python -m pre_commit install` le lance à chaque commit.
- GitHub Actions refait ces contrôles et les tests à chaque envoi sur `main` et à chaque pull request.
- `python -m rk_gifboard` ouvre la fenêtre ; `--simulation` utilise un faux clavier et n'envoie rien.
- `python -m rk_gifboard status` affiche l'état du clavier sans rien envoyer.
- `python -m rk_gifboard send-test` simule l'envoi d'une image de test ; `--real` l'envoie vraiment, après confirmation.
- Les tests n'utilisent jamais le vrai clavier.

## Organisation du projet

| Dossier | Contenu |
|---|---|
| `rk_gifboard/protocol` | paquets, liaison USB et envoi au clavier |
| `rk_gifboard/media` | ouverture et conversion des images et vidéos |
| `rk_gifboard/themes` | animations intégrées |
| `rk_gifboard/providers` | recherche sur GIPHY et KLIPY |
| `rk_gifboard/library` | animations gardées sur le disque |
| `rk_gifboard/ui` | fenêtre et pages |
| `tests` | tests, rangés comme le code |
| `packaging` | icône et construction du programme Windows |
| `docs` | [conception et protocole](docs/conception.md), [plan de réalisation](docs/plan-de-realisation.md) |

## Licence

[MIT](LICENSE)
