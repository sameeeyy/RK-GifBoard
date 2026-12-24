"""Disposition des 99 touches du S98 : numéro de LED, rectangle et position.

Table recopiée de la section [KEY] de Dev/0241/KB.ini, fichier du logiciel RK que l'application ne lit jamais.
Les coordonnées sont celles de son dessin du clavier, en pixels.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Key:
    led: int
    x: float
    y: float
    width: float
    height: float
    outline: tuple[tuple[float, float], ...] = ()  # contour d'une touche non rectangulaire

    @property
    def cx(self) -> float:
        """Centre horizontal : 0 pour la touche la plus à gauche, 1 pour la plus à droite."""
        return (self.x + self.width / 2 - _MIN_X) / (_MAX_X - _MIN_X)

    @property
    def cy(self) -> float:
        """Centre vertical : 0 pour la rangée du haut, 1 pour celle du bas."""
        return (self.y + self.height / 2 - _MIN_Y) / (_MAX_Y - _MIN_Y)


# (LED, gauche, haut, droite, bas), dans l'ordre de KB.ini
_RECTS = (
    (0, 30, 31, 58, 63),  # Esc
    (12, 118, 31, 146, 63),  # F1
    (18, 162, 31, 190, 63),  # F2
    (24, 206, 31, 234, 63),  # F3
    (30, 249, 31, 277, 63),  # F4
    (36, 316, 31, 344, 63),  # F5
    (42, 361, 31, 389, 63),  # F6
    (48, 405, 31, 433, 63),  # F7
    (54, 448, 31, 476, 63),  # F8
    (60, 515, 31, 543, 63),  # F9
    (66, 559, 31, 587, 63),  # F10
    (72, 603, 32, 631, 64),  # F11
    (78, 646, 32, 674, 64),  # F12
    (1, 30, 86, 58, 118),  # `
    (7, 73, 87, 101, 119),  # 1
    (13, 117, 87, 145, 119),  # 2
    (19, 162, 87, 190, 119),  # 3
    (25, 206, 87, 234, 119),  # 4
    (31, 249, 87, 277, 119),  # 5
    (37, 295, 87, 323, 119),  # 6
    (43, 338, 87, 366, 119),  # 7
    (49, 382, 87, 410, 119),  # 8
    (55, 425, 87, 453, 119),  # 9
    (61, 470, 87, 498, 119),  # 0
    (67, 514, 87, 542, 119),  # -
    (73, 559, 87, 587, 119),  # =
    (79, 602, 86, 674, 118),  # Backspace
    (91, 759, 86, 787, 118),  # NumLock
    (97, 803, 86, 831, 118),  # Num /
    (103, 847, 86, 875, 118),  # Num*
    (109, 891, 86, 919, 118),  # Num-
    (2, 30, 131, 78, 163),  # Tab
    (8, 96, 130, 124, 162),  # Q
    (14, 140, 130, 168, 162),  # W
    (20, 184, 130, 212, 162),  # E
    (26, 227, 130, 255, 162),  # R
    (32, 272, 130, 300, 162),  # T
    (38, 316, 130, 344, 162),  # Y
    (44, 361, 130, 389, 162),  # U
    (50, 405, 130, 433, 162),  # I
    (56, 448, 130, 476, 162),  # O
    (62, 493, 130, 521, 162),  # P
    (68, 536, 130, 564, 162),  # [
    (74, 582, 130, 610, 162),  # ]
    (81, 624, 130, 674, 162),  # Enter
    (92, 759, 131, 787, 163),  # Num7
    (98, 803, 131, 831, 163),  # Num8
    (104, 847, 131, 875, 163),  # Num9
    (110, 890, 131, 918, 208),  # Num+
    (3, 30, 174, 90, 206),  # CapsLock
    (9, 107, 174, 135, 206),  # A
    (15, 151, 174, 179, 206),  # S
    (21, 195, 174, 223, 206),  # D
    (27, 239, 174, 267, 206),  # F
    (33, 283, 174, 311, 206),  # G
    (39, 327, 174, 355, 206),  # H
    (45, 371, 174, 399, 206),  # J
    (51, 416, 174, 444, 206),  # K
    (57, 459, 174, 487, 206),  # L
    (63, 504, 174, 532, 206),  # ;
    (69, 548, 174, 576, 206),  # '
    (75, 591, 174, 619, 206),  # \
    (93, 759, 175, 787, 207),  # Num4
    (99, 802, 175, 830, 207),  # Num5
    (105, 847, 175, 875, 207),  # Num6
    (4, 30, 218, 68, 250),  # LShift
    (10, 129, 218, 157, 250),  # Z
    (16, 172, 218, 200, 250),  # X
    (22, 217, 218, 245, 250),  # C
    (28, 261, 218, 289, 250),  # V
    (34, 305, 218, 333, 250),  # B
    (40, 349, 218, 377, 250),  # N
    (46, 393, 218, 421, 250),  # M
    (52, 437, 218, 465, 250),  # ,
    (58, 482, 218, 510, 250),  # .
    (64, 525, 218, 553, 250),  # /
    (82, 570, 219, 630, 251),  # RShift
    (88, 659, 230, 687, 262),  # Up
    (94, 759, 218, 787, 250),  # Num1
    (100, 802, 218, 830, 250),  # Num2
    (106, 847, 218, 875, 250),  # Num3
    (5, 30, 262, 68, 294),  # LCtrl
    (11, 85, 263, 123, 295),  # LWin
    (17, 140, 263, 178, 295),  # LAlt
    (35, 194, 262, 456, 294),  # Space
    (53, 471, 262, 499, 294),  # RAlt
    (59, 515, 262, 543, 294),  # FN
    (65, 559, 262, 587, 294),  # RCtrl
    (83, 615, 274, 643, 306),  # Left
    (89, 659, 274, 687, 306),  # Down
    (95, 703, 275, 731, 307),  # Right
    (101, 759, 262, 829, 294),  # Num0
    (107, 848, 262, 876, 294),  # Num .
    (112, 891, 218, 919, 296),  # Enter
    (84, 704, 32, 732, 64),  # Delete
    (85, 703, 86, 731, 118),  # Home
    (86, 703, 130, 731, 162),  # PgUp
    (87, 703, 174, 731, 206),  # PgDn
    (76, 84, 219, 112, 249),  # ><
)

# Entrée en L : contour donné par UnRectKey, sans le point répété qui le referme
_OUTLINES = {81: ((623, 129), (623, 161), (634, 161), (634, 205), (673, 205), (673, 129))}

KEYS: tuple[Key, ...] = tuple(
    Key(led, left, top, right - left, bottom - top, _OUTLINES.get(led, ())) for led, left, top, right, bottom in _RECTS
)

# Bornes des centres, pour ramener cx et cy entre 0 et 1
_MIN_X = min(key.x + key.width / 2 for key in KEYS)
_MAX_X = max(key.x + key.width / 2 for key in KEYS)
_MIN_Y = min(key.y + key.height / 2 for key in KEYS)
_MAX_Y = max(key.y + key.height / 2 for key in KEYS)

# Rectangle qui entoure toutes les touches : gauche, haut, droite, bas
BOARD: tuple[float, float, float, float] = (
    min(key.x for key in KEYS),
    min(key.y for key in KEYS),
    max(key.x + key.width for key in KEYS),
    max(key.y + key.height for key in KEYS),
)

_INDEX = {key.led: index for index, key in enumerate(KEYS)}


def _zone(name: str, leds: str) -> tuple[str, frozenset[int]]:
    return name, frozenset(_INDEX[int(led)] for led in leds.split())


# Zones qu'on colorie d'un clic : identifiant -> (nom, positions dans KEYS). Les numéros sont ceux des LED,
# et les légendes (ZQSD) celles d'un clavier AZERTY.
ZONES: dict[str, tuple[str, frozenset[int]]] = {
    "all": ("Tout", frozenset(range(len(KEYS)))),
    "letters": _zone("Lettres", "8 14 20 26 32 38 44 50 56 62 9 15 21 27 33 39 45 51 57 63 10 16 22 28 34 40"),
    "zqsd": _zone("ZQSD", "14 9 15 21"),
    "digits": _zone("Chiffres", "7 13 19 25 31 37 43 49 55 61"),
    "f_row": _zone("Rangée F", "12 18 24 30 36 42 48 54 60 66 72 78"),
    "arrows": _zone("Flèches", "88 83 89 95"),
    "numpad": _zone("Pavé numérique", "91 97 103 109 92 98 104 110 93 99 105 94 100 106 101 107 112"),
}
