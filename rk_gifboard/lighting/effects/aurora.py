from math import sin

from ...themes.base import dark
from .base import PATHS, smooth, sway


class Aurora:
    """Larges rideaux ondulants qui dérivent dans la direction choisie."""

    id = "aurora"
    name = "Aurore"
    colors = ((0, 255, 90), (0, 190, 255), (150, 0, 255))
    direction = "right"
    uses_direction = True

    def draw(self, phase, colors, direction):
        image = []
        for along, across in PATHS[direction]:
            fold = along + 0.25 * sin(2.4 * across + 0.6 * phase)
            curtains = 0.6 * sin(3.1 * fold - 1.3 * phase) + 0.4 * sin(5.3 * fold - 2.6 * phase + 1)
            color = sway(colors, 1.7 * across + 1.1 * along - 0.5 * phase)
            level = 0.08 + 0.92 * smooth(0.58 + 0.7 * curtains)
            image.append(dark(color, level))
        return image
