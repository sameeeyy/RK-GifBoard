"""Réglages de l'éclairage, temps des animations et calcul d'une image."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock

from ..media.animation import Color
from ..themes.base import dark
from .effects import EFFECTS
from .effects.base import PATHS
from .layout import KEYS

PAINTED = "keys"  # « Mes touches » : une couleur fixe par touche, à côté des ambiances


@dataclass(frozen=True)
class LightSettings:
    effect: str
    colors: tuple[Color, ...]
    speed: int = 50
    direction: str = "right"
    brightness: int = 80
    keys: tuple[Color, ...] = ()  # le dessin, dans l'ordre de KEYS ; vide hors de « Mes touches »

    def __post_init__(self) -> None:
        if self.effect not in EFFECTS and self.effect != PAINTED:
            raise ValueError(f"effet inconnu : {self.effect}")
        if not isinstance(self.colors, tuple | list) or not 1 <= len(self.colors) <= 4:
            raise ValueError(f"il faut 1 à 4 couleurs : {self.colors!r}")
        object.__setattr__(self, "colors", tuple(checked_color(color) for color in self.colors))
        _check_speed(self.speed)
        if self.direction not in PATHS:
            raise ValueError(f"direction inconnue : {self.direction}")
        if not 0 <= self.brightness <= 100:
            raise ValueError(f"luminosité hors limites : {self.brightness}")
        if not isinstance(self.keys, tuple | list) or len(self.keys) != (len(KEYS) if self.still else 0):
            raise ValueError("le dessin donne une couleur à chaque touche, et les ambiances n'en ont pas")
        object.__setattr__(self, "keys", tuple(checked_color(color) for color in self.keys))

    @property
    def still(self) -> bool:
        """Image fixe : rien ne bouge avec le temps."""
        return self.effect == PAINTED


def checked_color(color: object) -> Color:
    """ValueError si ce n'est pas une couleur, même lue dans un fichier abîmé."""
    valid = isinstance(color, tuple | list) and len(color) == 3
    if not valid or not all(type(value) is int and 0 <= value <= 255 for value in color):
        raise ValueError(f"couleur incorrecte : {color!r}")
    return tuple(color)


def _check_speed(speed: int) -> None:
    if not 1 <= speed <= 100:
        raise ValueError(f"vitesse hors limites : {speed}")


def render(settings: LightSettings, phase: float) -> list[Color]:
    """Une couleur par touche, dans l'ordre de KEYS."""
    if settings.still:
        colors = settings.keys
    else:
        colors = EFFECTS[settings.effect].draw(phase, settings.colors, settings.direction)
    return [dark(color, settings.brightness / 100) for color in colors]


class Phase:
    """Temps des animations, en secondes à vitesse normale. Changer la vitesse ne fait pas sauter l'image."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = Lock()  # lue par le moteur et par l'aperçu
        self._value = 0.0
        self._since = clock()
        self._rate = _rate(LightSettings.speed)

    def now(self) -> float:
        with self._lock:
            return self._advance()

    def set_speed(self, speed: int) -> None:
        _check_speed(speed)
        with self._lock:
            self._advance()
            self._rate = _rate(speed)

    def _advance(self) -> float:
        now = self._clock()
        self._value += (now - self._since) * self._rate
        self._since = now
        return self._value


def _rate(speed: int) -> float:
    """De 0,25 à 2 fois la vitesse normale."""
    return 0.25 * 8 ** ((speed - 1) / 99)
