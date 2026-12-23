# RK Studio

Créez et envoyez des images et des animations sur l'écran du clavier **Royal Kludge RK S98** (version française, branché en USB).

RK Studio remplace la partie « écran » du logiciel RK. Les touches, les macros et l'éclairage restent dans le logiciel RK.

## Démarrer

Ouvrez `dist\RK Studio\RK Studio.exe`. Le programme a besoin de tout le dossier `RK Studio` : si vous le déplacez, déplacez le dossier entier.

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
- Le risque est faible, mais pas nul. RK Studio ne touche jamais au firmware.
- On ne sait pas encore ce que l'écran affiche après un envoi annulé.

## Ancien programme : ne pas utiliser

`run.py` et le dossier `rk_s98_daemon` sont un premier essai. **Ne lancez pas `run.py`** : sans option, il renvoie une image toutes les 30 secondes et à chaque changement de volume, ce qui use la mémoire du clavier. Son protocole contient aussi des erreurs.

## Où sont mes données ?

Dans `%LOCALAPPDATA%\RK Studio` : bibliothèque, réglages, compteur d'envois et journal des erreurs. La clé de recherche n'y est jamais écrite.

## Pour développer

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -n 4
.\.venv\Scripts\python.exe -m rk_studio --simulation
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

- `python -m rk_studio` ouvre la fenêtre ; `--simulation` utilise un faux clavier et n'envoie rien.
- `python -m rk_studio status` affiche l'état du clavier sans rien envoyer.
- `python -m rk_studio send-test` simule l'envoi d'une image de test ; `--real` l'envoie vraiment, après confirmation.
- Les tests n'utilisent jamais le vrai clavier.

La conception et le protocole sont décrits dans `docs/superpowers/specs/2026-12-23-studio-ecran-design.md`.
