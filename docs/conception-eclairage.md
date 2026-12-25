# Éclairage RVB du RK S98 : conception de la version 1

Statut : validée par l'utilisateur le 2026-12-24.
Plan : [plan-eclairage.md](plan-eclairage.md).
Complète [conception.md](conception.md), qui décrit l'écran et le protocole commun.

## But

Donner au clavier des animations lumineuses modernes, avec une interface plus agréable que celle du logiciel RK et
des effets qu'il n'a pas. L'utilisateur l'a demandé après la réussite de la partie écran.

## Objectifs de la version 1

- Une page « Éclairage » dans RK GifBoard, avec le clavier dessiné et animé en direct.
- Six ambiances : aurore, vagues, pluie, feu, plasma, respiration.
- Réglages : couleurs, vitesse, direction, luminosité.
- Préréglages enregistrés par l'utilisateur.
- L'animation continue quand la fenêtre est fermée, avec une icône près de l'horloge.

## Hors périmètre

Liste de la version 1. Depuis, la version 1.2 a ajouté l'effet réactif, la peinture touche par touche et l'animation en
direct par le récepteur 2,4 GHz : voir [conception-eclairage-2.md](conception-eclairage-2.md).

- **Version 2, juste après l'essai de la version 1 :** effet réactif, des ondes autour des touches frappées. Décidé par
  l'utilisateur le 2026-12-24. Règles : une touche sert seulement à placer l'onde, puis est oubliée ; rien ne va sur
  le disque, dans le journal ou sur le réseau ; l'écoute n'est active que pendant qu'un effet réactif est allumé.
- **Version 2, ensuite :** musique.
- **Après la version 1, proposé et non validé :** enregistrer un éclairage dans le clavier, voir « Sans fil ».
- **Version 3 :** superposition d'effets, peinture touche par touche, couleurs assorties à l'écran.
- Modifier les effets ou réglages enregistrés dans le clavier (commandes `04`, `06` et `0A` du logiciel RK).
- Animation en direct sans fil : voir « Sans fil ».
- Démarrage automatique avec Windows. Ajouté depuis à la demande de l'utilisateur : voir
  [Lancement avec Windows](#lancement-avec-windows).

Ce qui serait un échec même si les effets sont beaux : une frappe perturbée, un envoi de GIF cassé, un clavier bloqué
sur une image, ou un PC ralenti.

## Protocole

Trouvé par analyse statique de `DeviceDriver.exe` 1.0.6.8, puis **confirmé sur le clavier le 2026-12-24**
(firmware `7017`, câble USB, essai lancé par l'utilisateur).

Même collection HID que l'écran : `FF02:0002`, rapport Feature de 520 octets, identifiant `09`.

| Octets | Valeur |
|---|---|
| 0 à 7 | `09 08 00 00 01 00 7A 01` |
| 8 à 385 | 126 LED × 3 octets, dans l'ordre **vert, rouge, bleu** |
| 386 à 519 | zéros |

- Le numéro de LED est le dernier champ des lignes `K…` de `Dev/0241/KB.ini`. Il va de 0 à 112 pour 99 touches.
- Aucun mode à activer avant, et aucun accusé attendu : le logiciel RK n'en lit pas pour cette commande.
- Le logiciel RK attend 18 ms avant chaque envoi.

| Mesure ou constat de l'essai | Résultat |
|---|---|
| Rythme | 261 images en 10,6 s, soit 25 images/s, vague jugée fluide |
| Écriture d'un paquet | 16,6 ms en moyenne, 18,0 ms au pire |
| Couleurs | bonnes |
| Position d'Échap, Espace et Entrée du pavé numérique | bonne |
| Arrêt des envois | l'éclairage habituel revient seul après quelques secondes |

**Essai de l'application complète, le 2026-12-24 :** lancé par l'utilisateur avec une liste de points à vérifier (effets,
frappe, arrière-plan, envoi d'un GIF, débranchement, veille, fermeture). Réponse : « tout marche bien », sans détail par
point ni mesure.

Usure : ces images passent très probablement par la mémoire vive, car le logiciel RK en envoie en continu. C'est une
déduction, pas une observation.

## Sans fil

Question posée par l'utilisateur après la validation. Réponses tirées de l'analyse statique, **non essayées** au moment
de la version 1. L'animation en direct par le récepteur a ensuite été essayée et ajoutée : la conception à suivre est
celle de la version 1.2, [conception-eclairage-2.md](conception-eclairage-2.md#4-sans-fil).

| Possibilité | Ce que montre le logiciel RK |
|---|---|
| Effet intégré avec ses couleurs, sa vitesse et sa luminosité | enregistré par la commande `04` (128 octets), relisible par `84` |
| Une couleur fixe par touche | enregistrée par la commande `06`, un seul emplacement sur ce modèle (`GameGroupNum=1`) |
| Animation personnalisée enregistrée | aucune commande trouvée |
| Animation en direct par le récepteur 2,4 GHz | commande `88`, paquets de 20 octets dont 14 utiles, 200 octets au plus par image, touches groupées par couleur |

Précisions trouvées ensuite pour le récepteur (`258A:0150`, collection `FF02:0002`, rapport de sortie `13`) :

- Paquet de 20 octets : `13`, commande, nombre de paquets, index, `1` et longueur utile sur un octet, 14 octets utiles,
  somme des 19 premiers octets.
- Données : pour chaque couleur, vert, rouge, bleu, nombre de touches, puis leurs numéros. Les touches éteintes ne sont
  pas envoyées. Aucun accusé attendu.
- Le logiciel RK attend 12 ms par paquet pour ce modèle (`PackageTime`). Tout le clavier en 6 couleurs demande 9
  paquets, soit environ 8 images/s ; 12 touches allumées n'en demandent que 2, ce qui permettrait 25 images/s.
- Les commandes `07` (en ligne) et `05` (identité) ne font que lire et permettent de reconnaître le S98.

Rien n'a été trouvé pour le Bluetooth. L'enregistrement écrit sans doute dans la mémoire permanente : un clic par écriture, jamais en continu.

Premier essai proposé : lire et sauvegarder les réglages actuels avec `84`, puis écrire une couleur par touche par
câble, débrancher et vérifier qu'elle reste en sans fil. La commande `06` n'a pas de lecture connue : l'éclairage
personnalisé actuel, s'il existe, serait remplacé.

## Approches

1. **Une page dans RK GifBoard (retenue par l'utilisateur).** Une seule application partage le câble entre l'écran et
   l'éclairage. Quitter complètement l'application arrête l'animation.
2. **Une application séparée.** Plus légère, mais les deux programmes se disputeraient le clavier.
3. **Une page et un programme invisible.** Survit à la fermeture, mais ajoute du travail et des pannes possibles.

## Interface

    +--------------------------------------------------------------+
    | RK GifBoard                       * S98 FR branché (USB)     |
    +-------------+------------------------------------------------+
    | Éditeur     |  Éclairage                     [ Allumer  O=] |
    | Thèmes      |  +------------------------------------------+  |
    | GIF en ligne|  |    clavier dessiné, animé en direct      |  |
    | Bibliothèque|  +------------------------------------------+  |
    | Éclairage   |  (Aurore)(Vagues)(Pluie)(Feu)(Plasma)(Respir.) |
    |             |  Couleurs [#][#][#][+]     Direction  < > ^ v  |
    |             |  Vitesse ---o-----         Luminosité -----o-  |
    |             |  Préréglages [Mon aurore v] [Enregistrer]      |
    +-------------+------------------------------------------------+

- L'aperçu marche sans clavier et même éclairage éteint. Tout réglage s'y voit aussitôt.
- « Allumer » démarre l'envoi. Si c'est impossible, la raison est écrite à côté (câble, logiciel RK ouvert…).
- Un réglage qui ne sert pas à l'effet choisi est grisé.
- Couleurs : 1 à 4 par effet, avec un bouton pour revenir à celles d'origine.
- La barre du bas (« Envoyer au clavier ») est masquée sur cette page, sauf pendant un envoi de GIF et pour en montrer
  le résultat.
- Textes en français, style visuel actuel de l'application.

### Fermeture et arrière-plan

- Éclairage allumé : fermer la fenêtre la cache et l'animation continue. La première fois, une bulle l'explique.
- Éclairage éteint : fermer quitte l'application, comme aujourd'hui.
- Menu de l'icône : ouvrir, allumer ou éteindre, quitter.
- « Quitter » pendant un envoi de GIF pose la même question qu'aujourd'hui.
- Relancer RK GifBoard quand il est caché rouvre la fenêtre existante, au lieu d'un second programme bloqué.
- Une case « Rallumer à l'ouverture de l'application », décochée par défaut.

### Lancement avec Windows

Demandé par l'utilisateur le 2026-12-25. Les détails ci-dessous ont été choisis par le développeur.

- **Une case « Lancer avec Windows »**, décochée par défaut, à côté de « Rallumer à l'ouverture de l'application » : les
  deux vont ensemble. La fenêtre de réglages existante ne concerne que la recherche de GIF.
- **Pour l'utilisateur actuel, sans droits administrateur :** valeur `RK GifBoard` de
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, avec le chemin entre guillemets et `--background`. Au-delà de
  260 caractères, Windows ne la lancerait pas : la case refuse.
- **La case montre l'état réel**, relu à chaque affichage de la page et jamais gardé par l'application. Un refus fait
  dans le Gestionnaire des tâches ou les Paramètres (`StartupApproved\Run`, premier octet impair) la décoche. La cocher
  efface ce refus, car c'est un nouveau choix de l'utilisateur. Ce format n'est pas documenté par Microsoft.
- **Cette copie seulement :** si Windows lance un autre dossier, la case est décochée ; la cocher remplace l'ancien chemin.
- **Programme construit seulement :** depuis les sources, le chemin serait celui du Python du projet. En simulation, rien
  ne doit changer dans Windows. Dans ces deux cas la case est grisée et l'explique.
- **Ouverture discrète :** pas de fenêtre, seulement l'icône. À l'ouverture de session, la barre des tâches peut arriver
  après le programme : il l'attend 30 secondes, puis affiche la fenêtre pour ne jamais rester inaccessible.
- **Fin de session :** la fenêtre est créée sans être montrée, sinon Windows ne préviendrait pas le programme.
- **Déjà ouvert :** un lancement discret s'arrête sans montrer la fenêtre existante. Un lancement normal la montre.
- **Éclairage :** il ne se rallume que si « Rallumer à l'ouverture de l'application » est cochée. Aucun envoi vers
  l'écran ne part tout seul.
- **Essai réel :** lancement avec Windows testé par l'utilisateur le 2026-12-25.

## Règles de fonctionnement

- **Rythme :** 25 images/s, avec au moins 18 ms de pause entre deux envois. En cas de retard, des images sont sautées,
  jamais accumulées.
- **Partage du câble :** avant un envoi de GIF ou une mise à l'heure, l'éclairage s'arrête et libère le clavier.
  Il reprend seul ensuite, même si l'envoi a échoué ou a été annulé.
- **Logiciel RK ouvert :** l'éclairage se met en attente et reprend quand il est fermé.
- **Débranchement ou veille :** mise en attente, nouvel essai toutes les 2 secondes. Contrairement à un GIF, reprendre
  seul est acceptable : l'utilisateur a laissé l'éclairage allumé et rien n'est enregistré.
- **Version inconnue du clavier :** éclairage refusé. Seul le firmware `7017` a été essayé.
- **Arrêt :** l'application cesse d'envoyer et le clavier reprend son éclairage habituel.
- **Confort visuel :** aucun effet ne fait clignoter tout le clavier plus de 3 fois par seconde, même au maximum.
- **Charge :** viser moins de 5 % d'un cœur. L'aperçu ne se dessine pas quand il n'est pas visible. Mesurée en
  simulation, 30 s par effet : 5,3 à 7,8 % d'un cœur page visible, 1,1 à 2,6 % fenêtre cachée. L'objectif est tenu en
  arrière-plan et légèrement dépassé tant que la page est ouverte, ce qui est accepté.
- L'éclairage n'empêche pas la mise en veille du PC.

## Sécurité

- La commande `08` rejoint la liste blanche du transport, avec un contrôle strict : en-tête exact et octets de fin nuls.
- Les commandes d'éclairage qui enregistrent (`04`, `06`, `0A`) et le rapport `05` restent refusés.
- La version 1 ne lit aucune frappe et n'écoute aucun son.

## Composants

| Élément | Rôle |
|---|---|
| `protocol/packets.py` | construit le paquet `08`, fonction pure |
| `lighting/layout.py` | les 99 touches : rectangle, numéro de LED, position |
| `lighting/effects/` | un fichier par effet : un instant, les touches et les réglages donnent une couleur par touche |
| `lighting/settings.py` | réglages vérifiés, temps de l'animation et calcul d'une image |
| `lighting/engine.py` | fil d'envoi : rythme, pause, reprise, états |
| `lighting/store.py` | réglages et préréglages |
| `ui/lighting_panel.py`, `ui/keyboard_view.py` | page et clavier dessiné |
| `ui/lighting_controller.py` | lien entre l'interface et le moteur |
| `ui/tray.py` | icône près de l'horloge |
| `startup.py` | lancement avec Windows |
| `ui/single_window.py` | un second lancement rouvre la fenêtre existante |

- Les effets ne connaissent ni le clavier USB ni l'interface. Pour un même instant, ils donnent toujours le même résultat.
- La table des touches est écrite dans le projet : l'application ne dépend pas de l'installation du logiciel RK.
- L'aperçu et le clavier utilisent les mêmes calculs de couleurs.
- `UploadController` demande au moteur de libérer le clavier et attend sa confirmation avant d'ouvrir le sien.

### Points d'attention dans le code actuel

- `Settings.save` réécrit tout `settings.json` avec deux valeurs. L'éclairage utilise donc son propre fichier,
  `lighting.json`, écrit puis renommé. Un fichier abîmé redonne les valeurs d'origine sans bloquer l'application.
- `FakeTransport` garde chaque paquet envoyé et la simulation attend 60 ms par paquet. À 25 images/s, il faut un
  clavier simulé qui ne garde que la dernière image et répond sans attendre.
- `HidTransport` réserve le clavier : le moteur doit le fermer réellement, pas seulement cesser d'envoyer.

## Étapes

1. Essai réel : taper du texte pendant l'animation, avec le programme de test existant. Arrêt si la frappe est gênée.
2. Paquet, table des touches, moteur et clavier simulé.
3. Les six effets.
4. Page Éclairage, aperçu et préréglages.
5. Partage du câble avec l'écran, arrière-plan et icône.
6. Essai réel complet, lancé par l'utilisateur : 30 minutes d'animation, puis envoi d'un GIF d'une image au milieu.
7. README, conception.md et programme Windows.

## Tests

- Paquet comparé octet par octet à celui de l'essai réussi.
- 99 touches, numéros de LED uniques, tous inférieurs à 126.
- Chaque effet : même résultat au même instant, couleurs valides, réglages extrêmes, limite de 3 clignotements.
- Moteur avec clavier simulé : retard, débranchement, logiciel RK ouvert, arrêt pendant une attente.
- Envoi de GIF pendant l'éclairage : libération avant l'envoi, reprise après réussite, échec et annulation.
- Fermeture, réouverture par un second lancement, arrêt complet sans fil oublié.
- Les tests n'utilisent jamais le vrai clavier.

## Laissé au développeur

Formules exactes des effets, couleurs d'origine, dessin des touches, correction de luminosité des LED et format interne
de `lighting.json`.

## Décisions prises pendant la réalisation

- **Clignotement touche par touche :** à la vitesse maximale, au plus 25 % des touches clignotent plus de 3 fois dans
  une même seconde. La limite sur tout le clavier ne suffisait pas : le feu clignotait fort avec des couleurs contrastées.
- **Couleurs et direction :** gardées pour chaque effet, y compris sur le disque. Vitesse et luminosité sont communes.
- **Résultat d'un envoi :** montré aussi sur la page Éclairage, et par une bulle de l'icône quand la fenêtre est cachée
  ou réduite, pour qu'un échec ne passe pas inaperçu.
- **Une seule fenêtre :** les noms réservés dans Windows sont propres à chaque utilisateur, pour que deux personnes
  connectées ne se gênent pas.
- **Un seul programme par clavier :** au contraire, le nom qui réserve le clavier est commun à tous les utilisateurs
  connectés. L'ancien nom est réservé aussi, pour exclure la version 1.0.0.
- **Erreur imprévue :** l'éclairage s'éteint et la page dit pourquoi jusqu'au rallumage. Une bulle de l'icône le dit
  quand la fenêtre est cachée ou réduite.
- **Pluie :** elle tombe vers le bas au départ.
