"""Réglages de l'éclairage, temps des animations et calcul d'une image."""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from threading import Lock

from ..media.animation import Color
from ..themes.base import dark
from .effects import EFFECTS
from .effects.base import BLACK, PATHS
from .layout import KEYS
from .reactive import Hit, draw_waves

PAINTED = "keys"  # « Mes touches » : une couleur fixe par touche, à côté des ambiances
_FAINT = 12  # à pleine luminosité : plus bas, une touche compte comme éteinte
REACTIVE = "reactive"  # « Réactif » : une onde par frappe, sur un fond


@dataclass(frozen=True)
class Layer:
    """Fond de l'effet réactif. Le dessin de « Mes touches » reste dans `LightSettings.keys`."""

    effect: str  # une ambiance ou « Mes touches »
    colors: tuple[Color, ...]
    direction: str

    def __post_init__(self) -> None:
        if self.effect not in EFFECTS and self.effect != PAINTED:
            raise ValueError(f"fond inconnu : {self.effect}")
        object.__setattr__(self, "colors", _checked_colors(self.colors))
        _check_direction(self.direction)


@dataclass(frozen=True)
class LightSettings:
    effect: str
    colors: tuple[Color, ...]
    speed: int = 50
    direction: str = "right"
    brightness: int = 80
    keys: tuple[Color, ...] = ()  # le dessin, dans l'ordre de KEYS ; vide si « Mes touches » ne sert pas
    size: int = 50  # portée des ondes de l'effet réactif
    ground: Layer | None = None  # sous les ondes ; None : noir
    ground_brightness: int = 80  # celle du fond ; `brightness` est alors celle des ondes

    def __post_init__(self) -> None:
        if self.effect not in EFFECTS and self.effect not in (PAINTED, REACTIVE):
            raise ValueError(f"effet inconnu : {self.effect}")
        object.__setattr__(self, "colors", _checked_colors(self.colors))
        _check_speed(self.speed)
        _check_direction(self.direction)
        for brightness in (self.brightness, self.ground_brightness):
            if not 0 <= brightness <= 100:
                raise ValueError(f"luminosité hors limites : {brightness}")
        if not 1 <= self.size <= 100:
            raise ValueError(f"taille hors limites : {self.size}")
        if self.ground is not None and not (self.effect == REACTIVE and isinstance(self.ground, Layer)):
            raise ValueError("seul l'effet réactif a un fond")
        painted = self.still or (self.ground is not None and self.ground.effect == PAINTED)
        if not isinstance(self.keys, tuple | list) or len(self.keys) != (len(KEYS) if painted else 0):
            raise ValueError("le dessin donne une couleur à chaque touche, et n'existe que s'il est montré")
        object.__setattr__(self, "keys", tuple(checked_color(color) for color in self.keys))

    @property
    def faint(self) -> int:
        """Une touche dont une composante atteint cette valeur est voulue allumée, même faiblement."""
        level = self.ground_brightness if self.ground else self.brightness
        return max(1, _FAINT * level // 100)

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


def _checked_colors(colors: object) -> tuple[Color, ...]:
    if not isinstance(colors, tuple | list) or not 1 <= len(colors) <= 4:
        raise ValueError(f"il faut 1 à 4 couleurs : {colors!r}")
    return tuple(checked_color(color) for color in colors)


def _check_direction(direction: str) -> None:
    if direction not in PATHS:
        raise ValueError(f"direction inconnue : {direction}")


def _check_speed(speed: int) -> None:
    if not 1 <= speed <= 100:
        raise ValueError(f"vitesse hors limites : {speed}")


def render(settings: LightSettings, phase: float, hits: Sequence[Hit] = ()) -> list[Color]:
    """Une couleur par touche, dans l'ordre de KEYS. Les frappes ne servent qu'à l'effet réactif."""
    if settings.effect == REACTIVE:
        return _draw_reactive(settings, phase, hits)
    colors = _draw(settings, settings.keys, phase)
    return [dark(color, settings.brightness / 100) for color in colors]


def _draw_reactive(settings: LightSettings, phase: float, hits: Sequence[Hit]) -> list[Color]:
    below = settings.ground_brightness if settings.ground else 0
    # Le plus lumineux des deux est dessiné en plein, l'autre à proportion : les limites de confort des ondes se
    # calculent ainsi comme à pleine lumière.
    most = max(settings.brightness, below)
    if not most:
        return [BLACK] * len(KEYS)
    colors = [BLACK] * len(KEYS)
    if below:
        colors = [dark(color, below / most) for color in _draw(settings.ground, settings.keys, phase)]
    if settings.brightness:  # à 0, des ondes noires assombriraient le fond
        waves = tuple(dark(color, settings.brightness / most) for color in settings.colors)
        colors = draw_waves(colors, hits, phase, waves, settings.size)
    return [dark(color, most / 100) for color in colors]


def _draw(layer: LightSettings | Layer, keys: tuple[Color, ...], phase: float) -> list[Color]:
    if layer.effect == PAINTED:
        return list(keys)
    return EFFECTS[layer.effect].draw(phase, layer.colors, layer.direction)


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
