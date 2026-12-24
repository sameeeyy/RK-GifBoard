# Studio pour l'écran du RK S98 — conception

Statut : validée par l'utilisateur le 2026-12-23, avec ajout de la recherche de GIF en ligne.

## But

Remplacer la partie « écran » du logiciel RK, très limitée, par une application Windows moderne qui crée,
prévisualise et envoie des images et animations sur l'écran 320×172 du RK S98, sans risque de bloquer le clavier.

Demandé : un meilleur outil que celui de RK, un rendu plus moderne, le respect des limites matérielles.
Constat accepté : les menus internes du clavier sont dans un firmware chiffré et ne sont pas modifiés. La
modernisation passe par le contenu affiché dans l'écran d'animation.

## Objectifs

- Importer GIF, images et vidéos courtes par glisser-déposer.
- Chercher un GIF en ligne depuis l'application (GIPHY, ou un autre fournisseur) et l'ouvrir dans l'éditeur.
- Recadrer, zoomer, couper, régler la vitesse, ajouter du texte.
- Voir un aperçu fidèle : 320×172, RGB565, vitesse réelle du clavier.
- Proposer des thèmes animés modernes, personnalisables (couleurs, texte).
- Garder une bibliothèque locale des animations, pour les renvoyer en un clic.
- Envoyer avec progression, annulation et message d'erreur clair.
- Synchroniser l'heure du clavier.

## Hors périmètre

- Firmware, `Update.exe`, bootloader : aucune fonction, aucun code.
- Touches et macros : restent dans le logiciel RK. Évolution possible plus tard.
- Éclairage : hors périmètre au départ, ajouté le 2026-12-24 sous forme d'animations en direct, voir
  [conception-eclairage.md](conception-eclairage.md). Les éclairages enregistrés dans le clavier restent au logiciel RK.
- Affichage en direct (CPU, musique) : voir « Usure ».
- Envoi sans fil : le récepteur n'expose pas le canal de 520 octets utilisé pour les images.

Ce qui serait un échec même si l'application marche : un clavier bloqué, ou un envoi parti sans action de l'utilisateur.

## Limites matérielles

| Limite | Valeur | Source |
|---|---|---|
| Taille | 320×172 | `Dev/0241/KB.ini`, `siScreen` |
| Couleurs | RGB565, octet fort en premier | fonction `0x4661c0` |
| Images | 60 au maximum | `MaxScreenFrame` |
| Temps d'affichage d'une image | 180 ms, soit environ 5,5 images/s | `DrawFrameTime` |
| Poids | 110 080 octets par image, 215 paquets | calculé |

Conséquence : une boucle à vitesse maximale dure 10,8 s au plus. Une vidéo fluide n'est pas possible ; les thèmes
sont dessinés pour environ 5 images/s (fondus lents, dérives, pulsations).

## Protocole filaire

Observé par analyse statique de `DeviceDriver.exe` 1.0.6.8
(SHA-256 `b9d137a8c5549f6e4a44f68d11fc507b3f63ebc3a5edfff5d4f59eb71f74ff3c`). Non encore confirmé sur le clavier.

Appareil admis : VID `258A`, PID `0241`, collection HID `FF02:0002`, rapport Feature de 520 octets, rapport Input de
8 octets, identifiant de rapport `09`. Version vue sur ce clavier : `7017`.

En-tête de 8 octets, puis 512 octets de données :

| Octet | Commande de contrôle | Données d'image |
|---|---|---|
| 0 | `09` | `09` |
| 1 | `0D` animation, `0B` heure | `0C` |
| 2 | `00` | `00` |
| 3 | `00` | numéro d'image |
| 4 | nombre de paquets (`01`) | numéro de paquet, 0 à 214 |
| 5 | index du paquet (`00`) | `00` (`ScreenCRC` absent) |
| 6-7 | longueur utile, octet faible en premier | idem |

Commande `0D`, 5 octets utiles : `état << 6 | index`, nombre d'images (2 octets), délai en ms (2 octets).
État : **1 = début, 0 = fin réussie, 2 = annulation**.

Déroulement :
1. Attendre 25 ms, envoyer `0D` état 1, délai = max(0, délai − 180). Attendre l'accusé.
2. Attendre 120 ms.
3. Pour chaque image, envoyer 215 paquets ; attendre l'accusé après chaque paquet.
4. Attendre 50 ms, envoyer `0D` état 0 avec le délai réel, ou état 2 si annulé ou en erreur. Attendre l'accusé.
5. Attendre 500 ms avant toute autre commande.

Accusé : octet 1 = `0A`, octet 2 = `06`, octet 3 non nul = accepté, octet 4 = numéro du dernier paquet.
L'octet 4 n'est comparé au numéro envoyé que pour les données d'image (`0C`). Pour la commande `0D`, seul l'octet 3
compte, comme dans `SetGIFParam` (`0x4128A0`) du logiciel RK. Délai maximal 8 s. Un refus fait renvoyer le paquet, 3 fois au plus (le logiciel RK n'a pas de borne ici ; la nôtre en a une).

Commande `0B` (heure), 14 octets utiles : volume, CPU, mémoire, année (2 octets), mois, jour, heure, minute, seconde,
jour de semaine (0 = dimanche, format Windows), puis zéros. Le profil `0241` n'active que l'heure et le volume : CPU et
mémoire restent à 0.

## Écarts de l'ancien prototype

Le prototype a été supprimé une fois RK GifBoard terminé. Cette partie reste utile pour comprendre ses échecs.

Le prototype `rk_s98_daemon` est réutilisé pour l'énumération HID et le rendu, mais son protocole doit être corrigé :

- Il termine l'envoi avec l'état 2, qui est l'annulation. C'est une cause probable d'images jamais affichées.
- La commande `0D` annonce 25 octets et met `05` dans deux champs. 25 est en réalité une pause en ms, 5 la longueur.
- Il place la batterie dans l'octet du CPU, et 0 dans celui du volume.
- Il lit les accusés sans les vérifier et sans délai maximal : il peut se bloquer.
- Il renvoie l'écran toutes les 30 s et à chaque changement de volume, soit au moins 2 880 écritures par jour.

La boucle `run` du prototype ne doit pas être utilisée telle quelle.

## Usure

Cette partie concerne l'écran. L'éclairage en direct n'enregistre rien, voir
[conception-eclairage.md](conception-eclairage.md).

Le logiciel RK nomme l'opération « BurnScreen » et rien ne montre un tampon d'affichage temporaire. On suppose donc que
chaque envoi écrit dans une mémoire flash, à durée de vie limitée. Règles :

- un envoi = un clic de l'utilisateur ; jamais d'envoi périodique ou automatique ;
- contenu identique au dernier envoi réussi : demander confirmation ;
- compteur d'envois visible.

## Recherche de GIF en ligne

- Une interface commune `GifProvider`, avec deux implémentations : **GIPHY** (par défaut) et **KLIPY**.
- Tenor est exclu : son API est fermée depuis le 30 juin 2026.
- L'utilisateur crée sa propre clé gratuite et la colle dans Réglages. Clé de base GIPHY : 100 appels par heure.
  La clé est gardée dans le Gestionnaire d'identification de Windows, jamais dans un fichier, un journal ou Git.
- Recherche lancée par Entrée ou le bouton, pas à chaque lettre. Tendances à l'ouverture de l'onglet. Résultats
  par pages de 24. Pas de cache (voir les règles ci-dessous) ; relancer la recherche affichée ne fait aucun appel.
- Filtre de contenu « tout public » par défaut, modifiable.
- La mention exigée par le fournisseur (par exemple « Powered by GIPHY ») est visible près des résultats. Les conditions
  d'usage officielles, dont le droit de garder un GIF dans la bibliothèque, sont à lire avant de coder cette partie.
- Choisir un GIF l'ouvre dans l'éditeur. Il n'est jamais envoyé directement au clavier.
- Téléchargement en HTTPS, 25 Mo au plus, type vérifié d'après le contenu. Un fichier téléchargé est traité comme non fiable.
- Seuls le texte cherché et la clé partent chez le fournisseur. Sans clé ou sans Internet, le reste de l'application marche.

### Règles des fournisseurs, lues le 2026-12-23

- **GIPHY** ([API](https://developers.giphy.com/docs/api/), [points d'accès](https://developers.giphy.com/docs/api/endpoint/),
  [schéma](https://developers.giphy.com/docs/api/schema/)) : ne garder en cache ni les réponses ni les adresses, ne pas
  stocker de copie des GIF, ne pas modifier les adresses reçues, ne pas filtrer ni réordonner, afficher « Powered By
  GIPHY » (logo officiel demandé pour une clé de production). Clé de base : 100 appels par heure.
  Conditions juridiques complètes : page inaccessible (403), **non lues**.
- **KLIPY** ([recherche](https://docs.klipy.com/gifs-api/gifs-search-api),
  [intégration](https://docs.klipy.com/integration-requirements), [conditions](https://klipy.com/support/api-terms)) :
  mêmes interdictions de stockage ; texte « Search KLIPY » imposé dans le champ ; clé de test : 100 appels par heure.
  Les paramètres publicitaires, facultatifs, ne sont pas envoyés. Une mauvaise clé donne 404 (constaté).
- Conséquence : le GIF choisi passe par un dossier temporaire effacé aussitôt. **La bibliothèque ne gardera qu'une
  référence pour les GIF en ligne**, pas l'image.
- Non précisé dans les pages lues : recadrer un GIF ou l'enregistrer dans un clavier pour un usage personnel.

## Sécurité

- Liste blanche : PID `0241` et forme exacte de la collection. Autre version que `7017` : avertir et demander.
- Seules les commandes `08` (éclairage en direct, voir [conception-eclairage.md](conception-eclairage.md)), `0B`,
  `0C` et `0D` peuvent être construites. Le transport refuse tout autre octet de commande et
  tout autre identifiant de rapport, en particulier le rapport `05`.
- Refuser l'envoi si `DeviceDriver.exe` est ouvert : deux programmes ne doivent pas écrire en même temps.
- Mode simulation par défaut pendant le développement ; l'envoi réel demande une action explicite.
- Débranchement : arrêt immédiat, sans reprise automatique.

« Faible risque » ne veut pas dire « risque nul » : le comportement du firmware sur un envoi interrompu est inconnu.

## Approches

1. **Python + PySide6, en faisant évoluer le prototype (retenue).** Réutilise le code et Python déjà installé ;
   Pillow et PyAV couvrent images et vidéos. Exécutable plus lourd.
2. **Application web locale.** Interface facile à styliser, mais deux programmes à faire communiquer.
3. **C# / WPF.** Très intégré à Windows, mais tout le prototype est à réécrire.

L'utilisateur a choisi le studio d'écran plutôt que le remplacement complet ou un firmware modifié. Le choix de
Python + PySide6 est une proposition.

## Interface

    +--------------------------------------------------------------+
    | RK GifBoard                       * S98 FR branché (USB)     |
    +-------------+------------------------------------------------+
    | Bibliothèque|        +------------------------------+        |
    | Thèmes      |        |       aperçu 320 x 172       |        |
    | GIF en ligne|        +------------------------------+        |
    | Importer    |   |> |=======o--------------|  42/60 images    |
    |             |   Cadrage   Vitesse   Texte   Couleurs         |
    +-------------+------------------------------------------------+
    | Durée 7,6 s - envoi estimé          [ Envoyer au clavier ]   |
    +--------------------------------------------------------------+

Thème sombre, français. Clavier absent ou sans fil : tout reste utilisable sauf « Envoyer », avec la raison affichée.

## Composants

- `protocol/` : construction des paquets (fonctions pures), transport HID avec délais, session d'envoi.
- `media/` : import, cadrage, choix des images, conversion RGB565.
- `providers/` : recherche et téléchargement de GIF, sans dépendance à l'interface.
- `themes/` : générateurs d'images (horloge décorative exclue : elle serait figée).
- `library/` : projets et vignettes, dans le dossier de données de l'utilisateur.
- `last-sent/` : la dernière animation envoyée avec succès, dans le même format. Le fichier porte l'empreinte de l'envoi.
  Rouverte au démarrage, sauf au-delà de 40 Mo ou pour un GIF en ligne, dont seule l'origine est gardée et qui n'est
  rechargé que sur un clic.
- `ui/` : fenêtres PySide6 ; l'envoi se fait hors du fil d'interface.

`ui` et `media` ne connaissent pas les octets du protocole.

## Étapes

1. Protocole corrigé, avec clavier simulé et tests octet par octet.
2. **Essai réel : une image fixe**, avec accord explicite. Puis 2 images, puis 60. Arrêt au premier écart.
3. Import, cadrage, aperçu, envoi.
4. Recherche de GIF en ligne, thèmes, texte, bibliothèque.
5. Exécutable Windows.

Les étapes 3 à 5 ne démarrent que si l'étape 2 réussit.

## Tests

- Paquets comparés aux octets attendus ci-dessus.
- Clavier simulé : succès, refus, silence, mauvais numéro, débranchement, annulation à chaque étape.
- Une annulation ou une erreur ne produit jamais l'état 0.
- Le transport refuse toute commande hors liste.
- Couleurs de référence en RGB565 ; durée conservée quand des images sont retirées.

## À confirmer sur le clavier

Essai du 2026-12-23, lancé par l'utilisateur, firmware `7017` : **1 image envoyée, affichage correct** (confirmé par
l'utilisateur). Durée 13,7 s.

Deuxième essai le même jour : **2 images, animation correcte** (confirmé par l'utilisateur, délai demandé 1000 ms).
Durée 26,6 s, 432 paquets, donc aucun renvoi. En moyenne par paquet : écriture 15,8 ms, attente de l'accusé 44,0 ms.

Troisième essai : **60 images, boucle complète affichée**, reprise à la première image après la dernière (confirmé par
l'utilisateur). Durée 775 s (12 min 55), 12 902 paquets, donc aucun renvoi. Écriture 16,1 ms, accusé 43,7 ms. Pendant
l'envoi, la molette ne répond pas ; les autres touches marchent.

Conséquence : compter environ **13 s par image**. Le programme attend surtout le clavier. L'interface doit annoncer
cette durée avant l'envoi, prévenir pour la molette et faciliter la réduction du nombre d'images. Envoyer sans
attendre les accusés est exclu : le logiciel RK ne le fait pas.

Reste à confirmer :

- Comportement après annulation : ancienne animation, écran vide ou autre.
- Nécessité de choisir « image personnalisée » dans le menu du clavier.
- Précision réelle du délai entre images (1000 ms demandé donne environ 1 s, non chronométré).

## Laissé au développeur

Bibliothèque HID, format des projets, nombre et style des premiers thèmes, outil de création de l'exécutable.

## Décisions prises pendant la réalisation

- **Accusés** : la file est vidée avant chaque envoi, car un accusé déjà en attente ne peut pas répondre au paquet suivant.
- **Fin sans réponse** : après l'état 0, l'état 2 n'est jamais envoyé, car l'animation est peut-être déjà validée.
- **Échec d'écriture USB** : traité comme un débranchement. L'envoi s'arrête, sans reprise.
- **Un seul programme** : un nom réservé dans Windows empêche deux RK GifBoard d'écrire en même temps.
- **Rythme régulier** : une animation déjà lente garde ses images d'origine. En rajouter coûterait 13 s d'envoi chacune.
- **Vidéos** : une image est lue toutes les 180 ms, la vitesse maximale de l'écran.
- **Découpe** : elle se fait par image sur la pellicule, à la demande de l'utilisateur, et non en secondes.
- **Thèmes** : 20 images de 250 ms, pour un envoi d'environ 4 min 20.
- **Bibliothèque** : une animation est un seul fichier, écrit puis renommé, donc jamais à moitié enregistré.
- **Mise à l'heure** : le volume envoyé est celui de Windows, ou 50 s'il est illisible.
- **Mise en veille** : bloquée pendant un envoi seulement.
- **Cadrage de départ** : l'image entière, avec des bandes noires si besoin. Le zoom 1 correspond à l'image entière.
- **Résolution** : version d'origine chez GIPHY, `hd` chez KLIPY. Les images importées ne sont réduites qu'au-delà de
  1280×688 ou de 400 Mo pour toute l'animation.
