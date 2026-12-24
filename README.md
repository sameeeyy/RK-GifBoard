# RK GifBoard

[![CI](https://github.com/sameeeyy/RK-GifBoard/actions/workflows/ci.yml/badge.svg)](https://github.com/sameeeyy/RK-GifBoard/actions/workflows/ci.yml)

Créez des images et des animations pour l'écran du clavier **Royal Kludge RK S98** (version française), et animez les lumières sous ses touches.

RK GifBoard remplace la partie écran du logiciel RK et ajoute ses propres animations lumineuses. Les touches, les macros et les réglages d'éclairage enregistrés dans le clavier restent dans le logiciel RK.

C'est un projet indépendant, sans lien avec Royal Kludge.

## Installer

Sous Windows 64 bits, téléchargez le fichier ZIP de la [dernière version](https://github.com/sameeeyy/RK-GifBoard/releases/latest), décompressez-le et ouvrez `RK GifBoard.exe`. Python n'est pas nécessaire. Gardez tout le dossier `RK GifBoard` ensemble.

Le programme n'est pas signé : Windows peut afficher un avertissement à la première ouverture.

### Depuis le code source

Il faut Windows, [Python 3.13](https://www.python.org/downloads/) ou plus récent, et Git.

```powershell
git clone https://github.com/sameeeyy/RK-GifBoard.git
cd RK-GifBoard
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m rk_gifboard
```

Pour fabriquer vous-même le programme Windows :

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

Cela crée `dist\RK GifBoard\RK GifBoard.exe`. Le programme a besoin de tout le dossier `RK GifBoard` : pour le déplacer, déplacez le dossier entier. `packaging\make_release.py` rassemble ensuite les licences et crée le fichier ZIP.

## Envoyer une animation sur l'écran

1. Branchez le clavier avec son câble USB et fermez le logiciel RK.
2. Ouvrez une image, un GIF ou une vidéo, ou choisissez un thème.
3. Réglez le cadrage, le début et la fin, le texte et les couleurs.
4. Cliquez sur « Envoyer au clavier » et laissez le câble branché jusqu'à la fin.

Rien n'est envoyé à l'écran sans un clic.

## Animer les lumières des touches

1. Fermez le logiciel RK. Branchez le câble USB, ou seulement le récepteur 2,4 GHz (voir « Sans câble »).
2. Ouvrez la page **Éclairage**. Le clavier dessiné montre le résultat, même sans clavier ou lumière éteinte.
3. Choisissez un effet, « Mes touches » ou « Réactif », et réglez-le.
4. Activez **Allumer**. Si la lumière ne peut pas démarrer, la raison est écrite à côté, et l'animation démarre seule une fois le problème réglé.

| Effet | Ce que l'on voit |
|---|---|
| Aurore | de larges rideaux de lumière qui ondulent |
| Vagues | des crêtes claires séparées par des creux sombres |
| Pluie | des gouttes séparées avec une traînée qui s'efface |
| Feu | des flammes qui montent de la rangée du bas |
| Plasma | des taches de couleur qui changent de forme et se mélangent |
| Respiration | tout le clavier qui s'allume et s'éteint lentement |

**Réglages :** une à quatre couleurs, vitesse, luminosité, et direction pour Aurore, Vagues et Pluie. Chaque effet garde ses couleurs et sa direction. « Couleurs d'origine » rend celles du départ.

**Choisir une couleur :** cliquez sur une pastille, puis dans le carré et la barre de teinte, ou tapez un code comme `#FFB454`. Le changement se voit aussitôt. « + » ajoute une couleur et « − » retire celle choisie. Les **palettes** remplacent d'un clic toutes les couleurs de l'effet. Les dix dernières couleurs choisies restent à portée de main.

### Mes touches

Donnez une couleur fixe à chaque touche.

- Cliquez ou glissez sur le clavier dessiné pour poser la couleur choisie.
- **Zones** colorie d'un clic : tout, les lettres, ZQSD, les chiffres, la rangée F, les flèches ou le pavé numérique.
- **Gomme** éteint les touches. Choisir une couleur la désactive.
- **Annuler** (ou Ctrl+Z) défait un geste entier, jusqu'à 50.

Le dessin est gardé quand vous fermez le programme.

### Réactif

Une onde part de chaque touche frappée. Réglez ses couleurs (une par frappe, à tour de rôle), sa vitesse, sa taille et le **fond** : noir, « Mes touches » ou l'un des six effets. Pour essayer sans rien allumer, cliquez sur une touche dessinée.

**Vos frappes restent privées :**

- Seules les touches du clavier RK comptent, et seulement pendant que l'effet réactif éclaire vraiment le clavier.
- Il ne retient que la position de la touche, le temps de dessiner l'onde.
- Rien n'est écrit sur le disque ou dans le journal, ni envoyé sur le réseau.
- Il ne peut ni ralentir ni bloquer ce que vous tapez.

### Préréglages

« Enregistrer » garde l'effet et tous ses réglages sous un nom, y compris un dessin ou le fond de l'effet réactif. Si le nom existe déjà, le programme demande avant de le remplacer. « Supprimer » retire le préréglage choisi, sans demander. Choisir un préréglage avec un dessin ou un fond remplace le vôtre : dans « Mes touches », « Annuler » retrouve l'ancien dessin.

Cochez « Rallumer à l'ouverture de l'application » pour que la lumière démarre avec le programme. La case n'est pas cochée au départ.

### Sans câble

Sans câble USB, la lumière passe seule par le **récepteur 2,4 GHz** du clavier, et revient au câble dès que vous le branchez. La page le signale. Le Bluetooth n'est pas pris en charge.

Le sans-fil a des limites :

- Quand tout le clavier est allumé, l'animation est moins fluide : 7 à 8 images par seconde, contre 25 avec le câble.
- Une image animée a 6 couleurs au plus, un dessin de « Mes touches » jusqu'à 25.
- Après 5 minutes sans toucher au PC, la lumière se met en pause pour ménager la batterie. Elle reprend à la première action.
- Envoyer un GIF et mettre à l'heure demandent toujours le câble.
- La batterie du clavier ne peut pas être lue depuis le PC : regardez l'écran du clavier.

### Laisser le programme ouvert

RK GifBoard dessine lui-même l'animation : **il doit rester ouvert**.

- Si vous fermez la fenêtre lumière allumée, le programme continue et son icône reste près de l'horloge, parfois derrière la petite flèche. Lumière éteinte, fermer la fenêtre quitte.
- **Pour le rouvrir :** cliquez sur l'icône, ou relancez RK GifBoard.
- **Pour éteindre la lumière ou quitter :** clic droit sur l'icône, puis « Quitter » pour quitter.

L'animation se met en pause pendant un envoi à l'écran ou une mise à l'heure, puis reprend seule. Elle attend aussi quand le logiciel RK est ouvert, quand le clavier est injoignable (débranché, éteint ou en veille) et quand l'ordinateur dort.

Rien n'est enregistré dans le clavier : quelques secondes après avoir éteint ou quitté, son éclairage habituel revient.

## Les pages

- **Éditeur** : l'aperçu montre les couleurs et la vitesse attendues sur le clavier. Faites glisser les poignées orange sur la bande d'images pour choisir le début et la fin.
- **Thèmes** : quatre animations dont vous choisissez les couleurs et le texte.
- **GIF en ligne** : cherchez sur GIPHY ou KLIPY. Il faut une clé gratuite : créez-la sur leur site, puis collez-la dans les réglages. Elle est rangée dans le Gestionnaire d'identification de Windows.
- **Bibliothèque** : vos animations enregistrées, prêtes à rouvrir. Les GIF en ligne sont gardés sous forme de liens, car ces services n'autorisent pas d'en conserver une copie.
- **Éclairage** : anime les lumières des touches, comme décrit plus haut.

## Les limites du clavier

### Écran

| Limite | Valeur |
|---|---|
| Taille de l'écran | 320 × 172 points |
| Nombre d'images | 60 au plus |
| Vitesse | environ 5 images par seconde |
| Durée d'envoi | environ 13 secondes par image, soit 13 minutes pour 60 |
| Liaison | câble USB seulement |

- La molette du clavier ne répond pas pendant l'envoi.
- L'animation déjà présente est remplacée. Elle ne peut pas être relue.
- Chaque envoi use probablement un peu la mémoire du clavier. Évitez les envois inutiles.
- Le risque est faible, mais pas nul. RK GifBoard ne touche jamais au logiciel interne du clavier.
- On ne sait pas encore ce que l'écran affiche après un envoi annulé.

### Lumières des touches

- Câble USB ou récepteur 2,4 GHz, seulement tant que RK GifBoard tourne et que le logiciel RK est fermé.
- Par câble, seule la version du clavier essayée jusqu'ici (7017) est animée. Sans câble, le programme vérifie seulement qu'il s'agit d'un S98.
- Les lumières ne réagissent pas à la musique.
- RK GifBoard ne démarre pas avec Windows : ouvrez-le vous-même.

## Où sont mes données ?

Dans `%LOCALAPPDATA%\RK GifBoard` : bibliothèque, réglages, réglages et préréglages d'éclairage, compteur d'envois et journal des erreurs. La clé de recherche n'y est jamais écrite.

Le programme s'appelait avant RK Studio. Au premier lancement, RK GifBoard copie les données de `%LOCALAPPDATA%\RK Studio` et retrouve votre clé. L'ancien dossier n'est pas modifié : vous pouvez le supprimer ensuite.

## Développer

Après l'installation depuis le code source :

```powershell
.\.venv\Scripts\python.exe -m pytest -n 4
.\.venv\Scripts\python.exe -m pre_commit run --all-files
.\.venv\Scripts\python.exe -m rk_gifboard --simulation
```

- `pre_commit` vérifie le style et la sécurité du code avec Ruff, et cherche des secrets avec detect-secrets. `python -m pre_commit install` le lance à chaque commit.
- GitHub Actions refait ces vérifications et les tests à chaque envoi sur `main` et à chaque demande de fusion.
- Une fois par mois, GitHub Actions cherche aussi des failles connues dans les dépendances avec pip-audit.
- `python -m rk_gifboard` ouvre la fenêtre ; `--simulation` utilise un faux clavier et n'envoie rien.
- `python -m rk_gifboard status` affiche l'état du clavier sans rien envoyer.
- `python -m rk_gifboard send-test` simule l'envoi d'une image d'essai ; `--real` l'envoie vraiment, après confirmation.
- Les tests n'utilisent jamais le vrai clavier.

## Organisation du projet

| Dossier | Contenu |
|---|---|
| `rk_gifboard/protocol` | paquets, liaison USB et sans fil, envoi au clavier |
| `rk_gifboard/lighting` | position des touches, effets, moteur d'animation et préréglages |
| `rk_gifboard/media` | ouverture et conversion des images et des vidéos |
| `rk_gifboard/themes` | animations fournies |
| `rk_gifboard/providers` | recherche GIPHY et KLIPY |
| `rk_gifboard/library` | animations enregistrées sur le disque |
| `rk_gifboard/ui` | fenêtre, pages et icône près de l'horloge |
| `tests` | tests, rangés comme le code |
| `packaging` | icône et fabrication du programme Windows |
| `docs` | [conception et protocole](docs/conception.md), [plan de réalisation](docs/plan-de-realisation.md), [conception de l'éclairage](docs/conception-eclairage.md) et [son plan](docs/plan-eclairage.md), [conception de la version 1.2](docs/conception-eclairage-2.md) et [son plan](docs/plan-eclairage-2.md) |

## Licence

Le code source est sous [licence MIT](LICENSE).

Le programme Windows fourni contient aussi des logiciels tiers, dont x264 et x265, et il est distribué dans son ensemble sous la licence GNU GPL version 3. Les détails sont dans son dossier `licenses`.
