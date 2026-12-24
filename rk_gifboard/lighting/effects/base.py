"""Outils communs des effets. Unité de longueur : la hauteur du clavier, égale dans les deux sens."""

from functools import lru_cache
from math import floor, sin
from typing import Protocol

from ...media.animation import Color
from ...themes.base import mix
from ..layout import KEYS

BLACK: Color = (0, 0, 0)
WIDTH = 3.5  # distance réelle entre les touches extrêmes : 861 pixels sur 244
PITCH = 0.18  # écart entre deux touches voisines, dans les deux sens

# Centre de chaque touche, dans l'ordre de KEYS
POINTS: tuple[tuple[float, float], ...] = tuple((key.cx * WIDTH, key.cy) for key in KEYS)

# Pour chaque direction, position de chaque touche le long du mouvement, puis en travers
PATHS: dict[str, tuple[tuple[float, float], ...]] = {
    "right": POINTS,
    "left": tuple((WIDTH - x, y) for x, y in POINTS),
    "up": tuple((1 - y, x) for x, y in POINTS),
    "down": tuple((y, x) for x, y in POINTS),
}


class Effect(Protocol):
    id: str
    name: str
    colors: tuple[Color, ...]  # d'origine
    direction: str  # d'origine
    uses_direction: bool

    def draw(self, phase: float, colors: tuple[Color, ...], direction: str) -> list[Color]: ...


def blend(colors: tuple[Color, ...], position: float) -> Color:
    """Couleur n à la position n, mélange entre deux ; la dernière rejoint la première."""
    index = floor(position)
    return mix(colors[index % len(colors)], colors[(index + 1) % len(colors)], position - index)


def sway(colors: tuple[Color, ...], angle: float) -> Color:
    """Aller et retour dans la palette, sans jamais mélanger la dernière couleur avec la première."""
    return blend(colors, (0.5 + 0.5 * sin(angle)) * (len(colors) - 1))


def smooth(value: float) -> float:
    """Passage doux de 0 à 1, borné des deux côtés."""
    value = min(max(value, 0.0), 1.0)
    return value * value * (3 - 2 * value)


@lru_cache(maxsize=4096)  # les mêmes cases reviennent pendant plusieurs images
def chance(column: int, step: int) -> float:
    """Nombre entre 0 et 1, sans rapport apparent d'une case à l'autre mais toujours le même pour une case."""
    value = (column * 374761393 + step * 668265263) & 0xFFFFFFFF
    value = ((value ^ value >> 13) * 1274126177) & 0xFFFFFFFF
    return (value ^ value >> 16) / 0xFFFFFFFF
