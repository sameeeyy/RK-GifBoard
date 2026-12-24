from math import cos, hypot, pi

from ...themes.base import dark
from .base import POINTS, WIDTH, blend

_PERIOD = 5.0
# Retard de chaque touche, en souffles : la lumière part du centre
_DELAYS = tuple(0.07 * hypot(x - WIDTH / 2, y - 0.5) for x, y in POINTS)


class Breathing:
    """Tout le clavier s'allume et s'éteint doucement, une couleur par souffle."""

    id = "breathing"
    name = "Respiration"
    colors = ((0, 200, 255), (130, 0, 255), (255, 0, 110))
    direction = "right"
    uses_direction = False

    def draw(self, phase, colors, direction):
        image = []
        for delay in _DELAYS:
            breath = phase / _PERIOD - delay
            level = 0.04 + 0.96 * (0.5 + 0.5 * cos(2 * pi * breath))
            image.append(dark(blend(colors, breath), level))
        return image
