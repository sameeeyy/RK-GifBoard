from math import hypot, sin

from ...themes.base import dark
from .base import POINTS, WIDTH, smooth, sway


class Plasma:
    """Bulles de couleur qui se déforment et se mélangent."""

    id = "plasma"
    name = "Plasma"
    colors = ((255, 0, 120), (110, 0, 255), (0, 200, 255))
    direction = "right"
    uses_direction = False

    def draw(self, phase, colors, direction):
        # Deux centres qui se promènent sur le clavier
        ax, ay = WIDTH * (0.5 + 0.4 * sin(0.43 * phase)), 0.5 + 0.6 * sin(0.61 * phase + 1)
        bx, by = WIDTH * (0.5 + 0.45 * sin(0.37 * phase + 2.5)), 0.5 + 0.6 * sin(0.53 * phase + 4)
        image = []
        for x, y in POINTS:
            a = sin(3.4 * hypot(x - ax, y - ay) - 1.1 * phase)
            b = sin(4 * hypot(x - bx, y - by) + 0.9 * phase)
            c = sin(2.3 * x + 1.9 * y + 0.7 * phase)
            level = 0.1 + 0.9 * smooth(0.6 + 0.4 * (a + b))
            image.append(dark(sway(colors, 0.95 * (a - b + c) + 0.3 * phase), level))
        return image
