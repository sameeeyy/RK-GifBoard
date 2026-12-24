"""Effet « Réactif » : une onde part de chaque touche frappée."""

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from math import hypot, sqrt
from operator import mul
from statistics import fmean
from threading import Lock
from typing import TYPE_CHECKING

from ..media.animation import Color
from .effects.base import POINTS, smooth

if TYPE_CHECKING:
    from .settings import Phase

COLORS: tuple[Color, ...] = ((0, 230, 255), (150, 60, 255), (255, 50, 150))  # d'origine
MAX_HITS = 16
LIFE = 1.3  # durée d'une onde, dans l'unité de `Phase` : la même pour toutes les tailles

_NEAR, _FAR = 0.22, 4.0  # chemin parcouru par l'onde aux tailles 1 et 100
_CLOSE = 0.3  # la lumière d'une onde baisse à cette distance de la touche frappée
# Lumière gardée au loin par une onde blanche sur fond noir. Plus forte, une frappe régulière ferait battre tout le
# clavier à son rythme, et clignoter une à une trop de touches. Une couleur qui tranche moins sur le fond en garde
# davantage, jusqu'à 2,5 fois plus.
_AFAR, _LEAST_CONTRAST = 0.11, 0.4
_CREST, _TRAIL = 0.7, 0.15  # largeur du front, et part de sa lumière que garde la traîne
# Largeur du bord devant l'onde, puis ce qu'elle gagne avec la portée : une grande onde va vite, et chaque touche doit
# s'allumer en plusieurs images.
_EDGE, _WIDENING = 0.19, 0.14
_ROUND = 1.5  # arrondit la montée et la descente de la lumière : ni départ brusque, ni pic pointu
_DAWN = 0.17  # part de la durée de l'onde pendant laquelle elle se lève autour de la touche frappée
_EASE = 1.25  # ralentissement de l'onde : 1, aucun
# Dernier recours, quand beaucoup de touches sont frappées ensemble. Un clignotement compte à partir de 0,2 fois la
# lumière d'un clavier tout blanc : les ondes n'en déplacent jamais autant, quel que soit le rythme.
_MOST_LIGHT = 0.17


def _closeness(distance: float) -> float:
    """De 1 sur la touche frappée à 0 au loin."""
    return 1 / (1 + (distance / _CLOSE) ** 5)


# Pour chaque touche frappée, la distance de chaque touche et sa proximité
_AROUND = tuple(
    tuple((distance, _closeness(distance)) for distance in (hypot(x - x2, y - y2) for x2, y2 in POINTS))
    for x, y in POINTS
)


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
        if not 0 <= index < len(POINTS):
            return  # sans rien en dire : même fausse, une position ne s'écrit nulle part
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
    levels = [0.0] * len(ground)  # part de la lumière qui vient de l'onde : 0, le fond ; 1, sa couleur
    mixes = [(0.0, 0.0, 0.0, 0.0)] * len(ground)  # lumière des ondes qui se croisent, puis leur poids total
    reach = _NEAR * (_FAR / _NEAR) ** ((size - 1) / 99)
    edge, tail = _EDGE + _WIDENING * reach, 0.25 + 0.5 * reach
    ground_light = fmean(map(_luminance, ground))
    for rank, hit in enumerate(reversed(hits)):
        # Une frappe peut arriver juste après la lecture de `phase`
        age = max(phase - hit.born, 0.0) / LIFE
        if age >= 1:
            continue
        front = reach * (1 - (1 - age) ** _EASE)
        front_close = _closeness(front)
        color = colors[hit.number % len(colors)]
        red, green, blue = (value * value for value in color)
        contrast = abs(_luminance(color) - ground_light)
        afar = _AFAR / max(contrast, _LEAST_CONTRAST)
        # Les plus anciennes faiblissent avant d'être chassées par une 17e frappe
        dawn = smooth(age / _DAWN)
        strength = (1 - smooth(age)) * min(1.0, 2 * (1 - rank / MAX_HITS)) ** 2
        for key, (distance, close) in enumerate(_AROUND[hit.index]):
            passed = front - distance  # négatif devant l'onde
            if passed <= -edge or passed >= tail:
                continue
            level = strength * (smooth(1 + passed / edge) ** _ROUND if passed < 0 else (1 - passed / tail) ** 1.5)
            if key != hit.index:  # la touche frappée s'allume aussitôt et garde tout son éclat
                level *= dawn * (afar + (1 - afar) * min(close, front_close))
                if passed > 0:  # un front net, puis une traîne plus douce
                    level *= _TRAIL + (1 - _TRAIL) * smooth(1 - passed / _CREST) ** _ROUND
            # La plus forte donne la lumière, sans rien ajouter ; toutes donnent la couleur, chacune selon sa force.
            if level > levels[key]:
                levels[key] = level
            weight = level * level
            mixed_red, mixed_green, mixed_blue, total = mixes[key]
            mixes[key] = (
                mixed_red + red * weight,
                mixed_green + green * weight,
                mixed_blue + blue * weight,
                total + weight,
            )
    if not any(levels):
        return ground

    gain = _gain(ground, levels, colors)
    image = []
    for color, level, mix in zip(ground, levels, mixes, strict=True):
        if level:
            color = _blend(color, mix, level * gain)
        image.append(color)
    return image


def _blend(ground: Color, mix: tuple[float, float, float, float], amount: float) -> Color:
    """Mélange de lumières et non de valeurs : la lumière d'une touche suit le carré de sa valeur."""
    red, green, blue = ground
    mixed_red, mixed_green, mixed_blue, total = mix
    rest, share = 1 - amount, amount / total
    return (
        round(sqrt(red * red * rest + mixed_red * share)),
        round(sqrt(green * green * rest + mixed_green * share)),
        round(sqrt(blue * blue * rest + mixed_blue * share)),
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
