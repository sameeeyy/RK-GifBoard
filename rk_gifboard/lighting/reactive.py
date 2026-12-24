"""Effet « Réactif » : une onde part de chaque touche frappée."""

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from math import hypot, sqrt
from operator import mul
from threading import Lock
from typing import TYPE_CHECKING

from ..media.animation import Color
from .effects.base import PITCH, POINTS, smooth

if TYPE_CHECKING:
    from .settings import Phase

COLORS: tuple[Color, ...] = ((0, 230, 255), (150, 60, 255), (255, 50, 150))  # d'origine
MAX_HITS = 16
LIFE = 1.0  # durée d'une onde, dans l'unité de `Phase` : la même pour toutes les tailles

_NEAR, _FAR = 0.22, 4.0  # chemin parcouru par l'onde aux tailles 1 et 100
# Un clignotement compte à partir de 0,2 fois la lumière d'un clavier tout blanc. Les ondes n'en déplacent jamais
# autant : quel que soit le rythme de la frappe, elles ne peuvent donc pas faire clignoter tout le clavier.
_MOST_LIGHT = 0.17

_DISTANCES = tuple(tuple(hypot(x - x2, y - y2) for x2, y2 in POINTS) for x, y in POINTS)


@dataclass(frozen=True, repr=False)  # jamais écrit dans un journal, même par erreur
class Hit:
    index: int  # position dans KEYS
    born: float  # instant de la frappe, selon `Phase`
    number: int  # rang de la frappe, qui choisit la couleur


class Ripples:
    """Frappes dont l'onde est encore visible, seule trace gardée des touches. S'utilise depuis tous les fils."""

    def __init__(self, phase: "Phase") -> None:
        self._phase = phase
        self._lock = Lock()
        self._hits: deque[Hit] = deque(maxlen=MAX_HITS)
        self._next = 0

    def hit(self, index: int) -> None:
        with self._lock:
            self._hits.append(Hit(index, self._forget_old(), self._next))
            self._next += 1

    def current(self) -> tuple[Hit, ...]:
        """De la plus ancienne à la plus récente."""
        with self._lock:
            self._forget_old()
            return tuple(self._hits)

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()

    def _forget_old(self) -> float:
        """Oublie les ondes finies et rend l'instant présent."""
        now = self._phase.now()
        while self._hits and now - self._hits[0].born >= LIFE:
            self._hits.popleft()
        return now


def draw_waves(
    ground: list[Color], hits: Sequence[Hit], phase: float, colors: tuple[Color, ...], size: int
) -> list[Color]:
    """Pose les ondes sur le fond. `hits` va de la frappe la plus ancienne à la plus récente."""
    levels = [0.0] * len(ground)  # de 0, le fond, à 1, la couleur de l'onde
    owners = [0] * len(ground)
    reach = _NEAR * (_FAR / _NEAR) ** ((size - 1) / 99)
    edge, tail = PITCH + 0.05 * reach, 0.25 + 0.35 * reach
    for rank, hit in enumerate(reversed(hits)):
        # Une frappe peut arriver juste après la lecture de `phase`
        age = max(phase - hit.born, 0.0) / LIFE
        if age >= 1:
            continue
        front = reach * (1 - (1 - age) ** 1.5)
        # Les plus anciennes faiblissent avant d'être chassées par une 17e frappe
        strength = (1 - smooth(age)) * min(1.0, 2 * (1 - rank / MAX_HITS))
        for key, distance in enumerate(_DISTANCES[hit.index]):
            passed = front - distance  # négatif devant l'onde
            if passed <= -edge or passed >= tail:
                continue
            level = strength * (1 + passed / edge if passed < 0 else (1 - passed / tail) ** 1.5)
            if level > levels[key]:
                levels[key], owners[key] = level, hit.number
    if not any(levels):
        return ground

    # Mélange de lumières et non de valeurs : la lumière d'une touche suit le carré de sa valeur
    levels = [level * level for level in levels]
    gain = _gain(ground, levels, colors)
    image = []
    for color, level, owner in zip(ground, levels, owners, strict=True):
        if level:
            color = _blend(color, colors[owner % len(colors)], level * gain)
        image.append(color)
    return image


def _blend(ground: Color, wave: Color, amount: float) -> Color:
    (red, green, blue), (red2, green2, blue2) = ground, wave
    rest = 1 - amount
    return (
        round(sqrt(red * red * rest + red2 * red2 * amount)),
        round(sqrt(green * green * rest + green2 * green2 * amount)),
        round(sqrt(blue * blue * rest + blue2 * blue2 * amount)),
    )


def _luminance(color: Color) -> float:
    red, green, blue = color
    return (0.2126 * red * red + 0.7152 * green * green + 0.0722 * blue * blue) / 65025


def _redness(color: Color) -> float:
    return color[0] * color[0] / 65025  # un clignotement rouge gêne même quand il éclaire peu


def _gain(ground: list[Color], levels: list[float], colors: tuple[Color, ...]) -> float:
    """Ce qu'il faut garder des ondes pour que, sur tout le clavier, elles déplacent peu de lumière."""
    gain = 1.0
    for measure in (_luminance, _redness):
        lights = [measure(color) for color in ground]
        wave_lights = [measure(color) for color in colors]
        low, high = min(wave_lights), max(wave_lights)
        # Au plus, ce que chaque touche peut gagner, et ce qu'elle peut perdre
        ways = [[max(high - light, 0.0) for light in lights], [max(light - low, 0.0) for light in lights]]
        total = sum(map(sum, ways))
        for way in ways:
            moved = sum(map(mul, levels, way))
            # Gagner puis perdre se voit comme un seul mouvement : les deux se partagent la limite
            allowed = _MOST_LIGHT * len(ground) * sum(way) / total if moved else 0.0
            if moved > allowed:
                gain = min(gain, allowed / moved)
    return gain
