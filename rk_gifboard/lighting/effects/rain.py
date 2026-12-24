from math import floor

from ...themes.base import dark
from ..layout import KEYS
from .base import PATHS, PITCH, POINTS, chance

_SPACING = 1.5  # une goutte par tronçon de cette longueur, dans chaque colonne
_TAIL = 0.8
_FRONT = 0.15  # allumage progressif de la touche où arrive la goutte

# Les rangées sont décalées : de haut en bas, une goutte suit les colonnes de touches (1, A, Q, W…), que donne
# le numéro de LED (six par colonne). Deux exceptions : « < » rejoint la colonne de Maj, → celle de Page suivante.
COLUMNS = tuple({76: 0, 95: 14}.get(key.led, key.led // 6) for key in KEYS)
_ROWS = tuple(int(y / PITCH) for _, y in POINTS)


class Rain:
    """Gouttes séparées, une file par colonne ou par rangée, avec une traîne qui s'éteint."""

    id = "rain"
    name = "Pluie"
    colors = ((0, 90, 255), (0, 230, 255), (120, 40, 255))
    direction = "down"
    uses_direction = True

    def draw(self, phase, colors, direction):
        columns = COLUMNS if direction in ("up", "down") else _ROWS
        image = []
        for (along, _), column in zip(PATHS[direction], columns, strict=True):
            speed = 0.9 + 0.5 * chance(column, -1)
            travelled = speed * phase + 50 * chance(column, -2) - along
            drop = floor(travelled / _SPACING)
            # Distance parcourue par la goutte depuis cette touche ; négative avant son arrivée
            passed = travelled - drop * _SPACING - _FRONT - chance(column, 2 * drop) * (_SPACING - _TAIL - _FRONT)
            level = 1 + passed / _FRONT if passed < 0 else (1 - passed / _TAIL) ** 1.5 if passed < _TAIL else 0
            color = colors[int(chance(column, 2 * drop + 1) * len(colors)) % len(colors)]
            image.append(dark(color, max(level, 0.03)))
        return image
