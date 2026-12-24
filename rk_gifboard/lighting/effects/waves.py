from math import cos, pi, sin

from ...themes.base import dark
from .base import PATHS, blend

_LENGTH = 1.1  # d'une crête à la suivante
_SPEED = 0.8


class Waves:
    """Crêtes lumineuses, chacune de sa couleur, séparées par des creux sombres."""

    id = "waves"
    name = "Vagues"
    colors = ((0, 60, 255), (0, 255, 200), (200, 0, 255))
    direction = "right"
    uses_direction = True

    def draw(self, phase, colors, direction):
        image = []
        for along, across in PATHS[direction]:
            crest = (_SPEED * phase - along + 0.12 * sin(3 * across + 0.7 * phase)) / _LENGTH
            level = 0.04 + 0.96 * (0.5 + 0.5 * cos(2 * pi * crest)) ** 2
            image.append(dark(blend(colors, crest), level))
        return image
