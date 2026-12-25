# Éclairage RVB du RK S98 : conception de la version 1.2

Statut : les trois ajouts et leur ordre ont été validés par l'utilisateur le 2026-12-24, ainsi que le sans-fil si l'essai
réussissait. Il a réussi le même jour. Construit en version 1.2.0 et essayé par l'utilisateur sur son clavier le
2026-12-24, avec une liste de sept points : tout est bon. Ondes plus douces, luminosité du fond et dernier GIF envoyé,
demandés après cet essai, ont été ajoutés puis validés par l'utilisateur le même jour : « tout est parfait ».
Plan : [plan-eclairage-2.md](plan-eclairage-2.md).
Complète [conception-eclairage.md](conception-eclairage.md), dont toutes les règles restent valables.

## But

Choisir ses couleurs facilement, colorier le clavier touche par touche, voir une onde partir de chaque touche frappée, et
garder tout cela sans câble.

## Hors périmètre

- Musique : prévue après le réactif.
- Enregistrer un éclairage dans le clavier (commandes `04`, `06`, `0A`) : proposé, pas demandé.
- Bluetooth : étudié le 2026-12-24, sans intérêt pour l'écran ni les lumières. Voir « Bluetooth » plus bas.
- Envoi de GIF sans fil : l'écran demande toujours le câble.

Ce qui serait un échec : une frappe ralentie ou enregistrée, une batterie vidée par un clavier oublié allumé, ou un
préréglage de la version 1.1 perdu.

## 1. Sélecteur de couleurs

- Intégré à la page, toujours visible. Il remplace la boîte de dialogue de Windows.
- Carré de nuances (saturation et clarté), barre de teinte, code couleur modifiable (`#RRVVBB`).
- Une pastille de l'effet est choisie ; le sélecteur la modifie en direct, sur l'aperçu et sur le clavier.
- « + » ajoute une pastille et la choisit.
- Palettes toutes prêtes : un clic remplace les couleurs de l'effet.
- Dix couleurs récentes, gardées entre deux lancements. Une couleur y entre quand on lâche la souris, pas pendant le
  glissement ; avec les flèches, après une courte pause.
- Utilisable au clavier : flèches dans le carré et la barre.

## 2. Mes touches

- Nouveau choix à côté des ambiances. Le dessin est fixe : vitesse, direction et couleurs de l'effet ne servent pas.
- Un clic ou un glissé sur le clavier dessiné donne la couleur du sélecteur aux touches survolées.
- Gomme : éteint les touches. Annuler (aussi Ctrl+Z) : défait un geste entier, 50 au plus.
- Zones en un clic : tout, lettres, ZQSD, chiffres, rangée F, flèches, pavé numérique.
- Le dessin est gardé entre deux lancements et enregistrable comme préréglage.

## 3. Réactif

- Une onde part de chaque touche frappée et s'éteint en s'éloignant. Couleurs (une par frappe, à tour de rôle), vitesse
  et taille réglables.
- Fond au choix : noir, mes touches, ou une des six ambiances avec ses propres couleurs.
- Cliquer sur une touche dessinée lance une onde : on peut essayer sans allumer.
- Une touche maintenue ne lance qu'une onde.

### Vie privée

- L'écoute n'est active que pendant que l'effet réactif anime réellement le clavier. Elle s'arrête en attente, en pause,
  éteint, ou avec un autre effet.
- Seules les frappes du S98 par câble (identifiant USB `258A:0241`) ou du récepteur 2,4 GHz (`258A:0150`) sont prises en
  compte.
- L'écoute transmet uniquement une position sur le clavier. Rien n'est écrit sur le disque, dans le journal ou envoyé sur
  le réseau, et une position est oubliée dès que son onde est éteinte.
- Lecture par « Raw Input » : Windows envoie une copie des événements. Le programme n'est jamais sur le chemin de la
  frappe, contrairement à un crochet clavier, et ne peut ni la ralentir ni la bloquer.

## 4. Sans fil

**Essai réel du 2026-12-24**, lancé par l'utilisateur, câble débranché, récepteur `258A:0150`. Identité lue :
`6, 0, 0, 0, 0, 121`, soit `Psd` lu en hexadécimal (`79`). Réponse de l'utilisateur : « tout est bon ».

| Scène | Paquets par image | Images/s |
|---|---|---|
| Tout le clavier, une couleur | 8 | 8,1 |
| Tout le clavier, 6 couleurs | 9 | 7,2 |
| 12 touches, 2 couleurs | 2 | 24,7 |
| 3 touches | 1 | 24,7 |

**Second essai, le même jour**, une vague de 6 couleurs sur tout le clavier, avec des pauses plus courtes que les 12 ms
du logiciel RK. L'utilisateur a jugé les quatre vagues propres, sans touche figée ni mauvaise couleur, et la frappe
normale ensuite.

| Pause après chaque paquet | Images/s |
|---|---|
| 12 ms | 7,4 |
| 9 ms | 9,3 |
| 6 ms | 12,4 |
| 4 ms, retenue depuis la 1.2.1 | 15,9 |

- Le câble est toujours préféré. Sans câble, l'éclairage passe seul par le récepteur, et revient au câble dès qu'il est
  branché.
- Avant toute couleur, le programme vérifie que le clavier répond et que c'est un S98. La version `7017` n'est exigée
  que par câble : par le récepteur, elle n'est pas lue.
- 6 couleurs au plus par image animée (et 6 de plus pour les ondes sur un fond), 25 pour un dessin fixe (limite de
  200 octets). Les touches presque noires, comparées à la plus vive de l'image, sont éteintes, ce qui allège l'envoi.
- Une image inchangée n'est renvoyée que toutes les 0,5 s, pour ménager la batterie.
- Après 5 minutes sans toucher au PC, l'éclairage sans fil s'arrête et reprend à la première action. Windows ne donne
  pour cela qu'une durée, jamais les touches.
- La page dit quand l'éclairage passe par le sans-fil.
- Le garde-fou n'accepte que trois commandes vers le récepteur : `88` (couleurs en direct), `05` et `07` (lecture, chacune
  sous une seule forme exacte).
- `07` répond 1 quand le clavier est en ligne, 0 quand il est éteint ou en veille.

## 5. Batterie : étudiée, abandonnée

Demandé par l'utilisateur le 2026-12-24 : lire la batterie sans fil et prévenir dans Windows à 15 %, en restant près de
l'horloge, avec une case pour le désactiver. **Le S98 ne transmet pas sa batterie au PC en 2,4 GHz par un moyen connu.**

| Piste | Résultat |
|---|---|
| Commande `4A` du logiciel RK (deux octets : niveau, état) | aucune réponse du clavier, demandée avec une longueur de 0 puis de 2 |
| Annonce spontanée `13 0A`, type `05` | jamais reçue, même quand l'écran du clavier est passé de 88 à 87 % pendant l'écoute |
| Allumage, branchement et débranchement du câble | seule une annonce de connexion (type `02`) arrive, à l'allumage |
| Réponses complètes à `07` et `05` | aucune valeur proche du pourcentage |
| Logiciel web de RK (`drive.rkgaming.com`, lu le 2026-12-24) | sa partie S98 par récepteur n'a pas de lecture de batterie, celle d'autres appareils RK en a une |

Aucun pourcentage ne sera estimé : un chiffre inventé serait pire que rien. L'alerte redeviendrait possible si une mise à
jour du clavier ou du logiciel RK ajoutait cette lecture. Le niveau reste visible sur l'écran du clavier.

## 6. Bluetooth : étudié, rien de construit

Étude du 2026-12-24, sans aucun envoi au clavier : logiciel RK 1.0.6.8 lu sans être lancé, et informations gardées par
Windows depuis une ancienne connexion.

| Constat | Origine |
|---|---|
| Le S98 s'annonce `RK-S98RGB`, identifiants `046D:B35A` (ceux de Logitech), fabricant `sinowealth_ltd.` | gardé par Windows |
| Bluetooth basse consommation, version 4.0 (`LmpVersion` 6) | gardé par Windows |
| Services : clavier (`1812`), batterie (`180F`, lecture et annonce), informations (`180A`), et un service privé `F200` avec une seule valeur `F202`, en lecture et écriture | gardé par Windows |
| Un niveau de batterie de 100 % a été enregistré ; date et exactitude inconnues | gardé par Windows |
| Le logiciel RK ne cherche en Bluetooth que `PID FA07` (`0x415D30`), absent ici, et `Cfg.ini` contient `DisableBT=1` | déduit |

- **Batterie :** seule piste sérieuse, mais uniquement quand le clavier est en mode Bluetooth. À confirmer en comparant
  le niveau affiché par Windows à celui de l'écran du clavier.
- **Écran :** aucun canal connu. Même s'il existait, l'attente des accusés (44 ms × 215 paquets, soit 9,4 s par image)
  resterait. Au débit théorique du Bluetooth 4.0 (192 kbit/s), une image prendrait environ 14 s, contre 13 s par câble.
  Les limites de 60 images et 180 ms ne dépendent pas de la liaison.
- **Lumières :** aucun canal connu. Le rôle de `F202` est inconnu ; il pourrait servir à la mise à jour du firmware. Ne
  rien y écrire.

## Approches

**Lire les touches.** Raw Input (retenu) ; crochet clavier, qui se place sur le chemin de chaque frappe ; lecture HID
directe, que Windows interdit pour un clavier.

**Ranger un dessin.** Dans les réglages de l'effet (retenu) : un préréglage se suffit à lui-même. Dans un fichier à part :
un préréglage pourrait perdre son dessin.

**Parler au récepteur.** Une sortie par type de liaison, derrière la même interface (retenu). Le moteur garde son rythme
et ses états et ne connaît pas les paquets.

## Compatibilité

`lighting.json` de la version 1.1 se charge sans perte. Les champs absents prennent leur valeur d'origine.

## Décisions prises pendant la réalisation

- **Flèches du sélecteur :** des appuis rapprochés forment un seul geste, terminé 800 ms après le dernier ou quand on
  quitte le sélecteur, pour ne pas remplir les couleurs récentes.
- **Gomme :** choisir une couleur, dans le sélecteur ou parmi les récentes, l'éteint.
- **Préréglages réactifs :** leur fond devient l'ambiance ou le dessin courant, comme un préréglage d'ambiance remplace
  les réglages de son effet. « Annuler » ne rend que le dessin.
- **Confort des ondes :** elles sont tenues à une limite plus stricte que les ambiances sur tout le clavier. La limite de
  25 % de touches qui clignotent vaut jusqu'à 4 frappes par seconde à la vitesse 50. Deux exceptions : au-delà de ces
  valeurs, la frappe de l'utilisateur donne le rythme ; et elle n'est établie que sur fond noir (ondes noires sur fond
  blanc : 41 % des touches).
- **Grandes ondes :** leur lumière baisse en s'éloignant de la touche, pour que le clavier entier ne batte pas.
- **Ondes qui se croisent :** demandé après l'essai. La plus forte donne la lumière, sans rien ajouter ; toutes donnent
  la couleur, chacune selon sa force. Le bord d'une onde s'élargit avec sa taille, sa montée et sa descente sont
  arrondies et elle dure 30 % de plus, pour que les touches s'allument et s'éteignent en plusieurs images.
- **Luminosité du fond :** demandée après l'essai, séparée de celle des ondes et gardée dans les préréglages. Un fichier
  plus ancien donne au fond la luminosité des ondes, comme avant. Les ondes ont aussi leur propre luminosité, distincte de
  celle des autres effets. Sans câble, une onde vive n'éteint pas un fond faible.
- **Fond et ondes sans fil :** l'utilisateur a vu des touches changer de couleur avant l'arrivée de l'onde. Les 6 couleurs
  étaient choisies sur toute l'image : une onde en prenait au fond, qui changeait partout (sur l'aurore, 630 touches non
  atteintes sur 632). Le fond est maintenant réduit à part, comme s'il était seul, et les ondes ont 6 couleurs à elles.
  Une image passe de 9 à 11 paquets au plus pendant une onde. Vérifié par le calcul, puis sur le clavier
  par l'utilisateur le 2026-12-24.
- **Départ d'une onde :** seule la touche frappée s'allume aussitôt ; les autres montent en 0,3 s à vitesse normale.
- **Ouverture du récepteur :** 3 s au plus, abandonnée dès qu'un envoi, un arrêt ou un câble l'attend.
- **Clavier toujours là :** la question `07` est posée sur le récepteur ouvert, toutes les 10 s, et la réponse lue entre
  deux images, sans interrompre la lumière.
- **Après 5 minutes sans action :** le récepteur n'est ni ouvert ni interrogé.
- **Câble :** pendant l'éclairage sans fil, il est aussi cherché toutes les 10 s, au cas où la fenêtre ne l'aurait pas vu
  revenir.
- **Charge du processeur :** en % d'un cœur, en simulation sans écran réel, 4 s par cas, pilote USB non compris. Mesurée
  avant que l'aperçu cesse de redessiner une image inchangée, ce qui allège « Mes touches » page visible.

  | Effet | Câble, page visible | Câble, page cachée | Sans fil, page visible | Sans fil, page cachée |
  |---|---|---|---|---|
  | Aurore | 5,5 | 1,2 | 7,4 | 3,1 |
  | Mes touches | 6,6 | 0,8 | 4,7 | 0,8 |
  | Réactif sur aurore, 8 frappes/s | 9,8 | 2,7 | 10,5 | 3,9 |

- **Clignotement sans fil :** sur 184 cas simulés, la réduction à six couleurs ne crée jamais de clignotement de tout le
  clavier au-delà de 3 fois par seconde.

## Tests

- Aucun test n'utilise le vrai clavier ni n'écoute les vraies frappes.
- Paquets sans fil comparés à ceux de l'essai réussi.
- Clignotement : la limite de 3 fois par seconde sur tout le clavier tient aussi avec une frappe très rapide.
- Rien de la frappe dans le journal, même en cas d'erreur.
