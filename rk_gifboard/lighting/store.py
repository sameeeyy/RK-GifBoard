"""Réglages et préréglages de l'éclairage, gardés entre deux lancements."""

import json
import logging
import os
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..media.animation import Color
from .effects import EFFECTS
from .layout import KEYS
from .reactive import COLORS
from .settings import PAINTED, REACTIVE, Layer, LightSettings, checked_color

log = logging.getLogger(__name__)

_NAME_LENGTH = 40
MAX_RECENT = 10
_WHITE: Color = (255, 255, 255)
_UNPAINTED: tuple[Color, ...] = ((0, 0, 0),) * len(KEYS)
_BRUSH: Color = (255, 180, 84)
_SIZE = LightSettings.size
_GROUND_BRIGHTNESS = LightSettings.ground_brightness
NO_GROUND = "none"


@dataclass(frozen=True)
class Look:
    """Ce qu'un effet garde pour lui quand on passe à un autre."""

    colors: tuple[Color, ...]
    direction: str
    # Ne servent qu'à l'effet réactif
    size: int = _SIZE
    ground: str = NO_GROUND  # ou « keys », ou une ambiance
    brightness: int | None = None  # celle des ondes ; None : pas encore choisie, comme la suivante
    ground_brightness: int | None = None


def default_look(effect: str) -> Look:
    if effect == PAINTED:
        return Look((_WHITE,), "right")  # ni couleurs ni direction ne servent au dessin
    if effect == REACTIVE:
        return Look(COLORS, "right")  # la direction ne sert pas
    return Look(EFFECTS[effect].colors, EFFECTS[effect].direction)


@dataclass
class LightingState:
    current: LightSettings
    presets: dict[str, LightSettings]
    restore: bool  # rallumer à l'ouverture de l'application
    tray_explained: bool  # l'explication de l'icône a déjà été montrée
    looks: dict[str, Look] = field(default_factory=dict)  # par effet, seulement ceux déjà utilisés
    recent: tuple[Color, ...] = ()  # couleurs choisies, la plus récente d'abord
    painting: tuple[Color, ...] = _UNPAINTED  # le dessin de « Mes touches », même quand un autre effet est choisi
    brightness: int = LightSettings.brightness  # commune à tous les effets, sauf au réactif qui a les siennes
    brush: Color = _BRUSH  # couleur que « Mes touches » pose sur les touches

    def remember(self, color: Color) -> None:
        self.recent = _newest((color, *self.recent))


def _newest(colors: Iterable[Color]) -> tuple[Color, ...]:
    """Chaque couleur une seule fois, à sa première place."""
    return tuple(dict.fromkeys(colors))[:MAX_RECENT]


def clean_name(text: str) -> str:
    """Nom de préréglage sans espaces autour, 40 caractères au plus."""
    return text.strip()[:_NAME_LENGTH].strip()


class LightingStore:
    def __init__(self, path: Path):
        self._path = path

    def load(self) -> LightingState:
        """Ce qui est abîmé reprend sa valeur d'origine ; le reste est gardé."""
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            data = {}
        looks = _looks(data.get("looks"))
        painting = _painting(data.get("painting"))
        first = looks.get("aurora") or default_look("aurora")
        current = _settings(data.get("current"), painting)
        current = current or LightSettings("aurora", first.colors, direction=first.direction)
        return LightingState(
            current=current,
            brightness=_brightness(data.get("brightness"), current.brightness),
            presets=_presets(data.get("presets")),
            restore=data.get("restore") is True,
            tray_explained=data.get("tray_explained") is True,
            looks=looks,
            recent=_recent(data.get("recent")),
            painting=painting,
            brush=_brush(data.get("brush")),
        )

    def save(self, state: LightingState) -> None:
        """Un échec est noté dans le journal : l'éclairage marche sans ce fichier."""
        temporary = self._path.with_suffix(".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(asdict(state)), encoding="utf-8")
            os.replace(temporary, self._path)
        except OSError:
            log.warning("Réglages de l'éclairage non enregistrés", exc_info=True)


def _settings(data: object, painting: tuple[Color, ...] | None = None) -> LightSettings | None:
    """None si une valeur manque ou ne convient pas. Les champs nés après la 1.1 prennent leur valeur d'origine.

    `painting` remplace un dessin abîmé. Sans lui, un tel préréglage de « Mes touches » est refusé."""
    try:
        effect = data["effect"]
        ground = _layer(data.get("ground")) if effect == REACTIVE else None
        if effect == PAINTED and painting is None:
            keys = data["keys"]
        elif effect == PAINTED or (ground and ground.effect == PAINTED):
            keys = _painting(data.get("keys"), painting or _UNPAINTED)
        else:
            keys = ()
        settings = LightSettings(
            effect,
            data["colors"],
            data["speed"],
            data["direction"],
            data["brightness"],
            keys,
            _size(data.get("size")),
            ground,
            # Avant ce réglage, le fond avait la luminosité des ondes.
            _brightness(data.get("ground_brightness", data["brightness"]), _GROUND_BRIGHTNESS)
            if effect == REACTIVE
            else _GROUND_BRIGHTNESS,
        )
    except (KeyError, TypeError, ValueError):
        return None
    # Le JSON peut aussi contenir 50.5 ou true, que les bornes laissent passer.
    return settings if type(settings.speed) is type(settings.brightness) is int else None


def _layer(data: object) -> Layer | None:
    """None, donc un fond noir, s'il manque ou ne convient pas."""
    try:
        return Layer(data["effect"], data["colors"], data["direction"])
    except (KeyError, TypeError, ValueError):
        return None


def _size(data: object) -> int:
    return data if type(data) is int and 1 <= data <= 100 else _SIZE


def _brightness(data: object, otherwise: int | None) -> int | None:
    return data if type(data) is int and 0 <= data <= 100 else otherwise


def _looks(data: object) -> dict[str, Look]:
    if not isinstance(data, dict):
        return {}
    looks = {}
    for effect, value in data.items():
        try:
            checked = LightSettings(effect, value["colors"], direction=value["direction"])
        except (KeyError, TypeError, ValueError):
            continue
        ground = value.get("ground")
        if ground not in (PAINTED, *EFFECTS):
            ground = NO_GROUND
        looks[effect] = Look(
            checked.colors,
            checked.direction,
            _size(value.get("size")),
            ground,
            _brightness(value.get("brightness"), None),
            _brightness(value.get("ground_brightness"), None),
        )
    return looks


def _presets(data: object) -> dict[str, LightSettings]:
    if not isinstance(data, dict):
        return {}
    presets = {}
    for text, value in data.items():
        name = clean_name(text)
        settings = _settings(value)
        # Un demi-caractère Unicode isolé ne peut pas être affiché.
        if settings and name.encode(errors="ignore").decode() == name != "":
            presets[name] = settings
    return presets


def _recent(data: object) -> tuple[Color, ...]:
    if not isinstance(data, list):
        return ()
    colors = []
    for value in data:
        try:
            colors.append(checked_color(value))
        except ValueError:
            continue
    return _newest(colors)


def _painting(data: object, otherwise: tuple[Color, ...] = _UNPAINTED) -> tuple[Color, ...]:
    """`otherwise`, tout noir par défaut, s'il manque ou ne convient pas."""
    try:
        return LightSettings(PAINTED, (_WHITE,), keys=data).keys
    except ValueError:
        return otherwise


def _brush(data: object) -> Color:
    try:
        return checked_color(data)
    except ValueError:
        return _BRUSH
