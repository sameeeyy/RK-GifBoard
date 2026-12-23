from math import floor

from ...themes.base import dark
from .base import PATHS, PITCH, chance

_SPACING = 1.3  # une goutte par tronçon de cette longueur, dans chaque colonne
_TAIL = 0.75
_FRONT = 0.15  # allumage progressif de la touche où arrive la goutte


class Rain:
    """Gouttes séparées, une file par colonne, avec une traîne qui s'éteint."""

    id = "rain"
    name = "Pluie"
    colors = ((0, 90, 255), (0, 230, 255), (120, 40, 255))
    uses_direction = True

    def draw(self, phase, colors, direction):
        image = []
        for along, across in PATHS[direction]:
            column = int(across / PITCH)
            speed = 0.9 + 0.5 * chance(column, -1)
            travelled = speed * phase + 50 * chance(column, -2) - along
            drop = floor(travelled / _SPACING)
            # Distance parcourue par la goutte depuis cette touche ; négative avant son arrivée
            passed = travelled - drop * _SPACING - _FRONT - chance(column, 2 * drop) * (_SPACING - _TAIL - _FRONT)
            level = 1 + passed / _FRONT if passed < 0 else (1 - passed / _TAIL) ** 2 if passed < _TAIL else 0
            color = colors[int(chance(column, 2 * drop + 1) * len(colors)) % len(colors)]
            image.append(dark(color, max(level, 0.03)))
        return image
