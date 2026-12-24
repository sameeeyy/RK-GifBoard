"""Réglages et préréglages de l'éclairage, gardés entre deux lancements."""

import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from .effects import EFFECTS
from .settings import LightSettings

log = logging.getLogger(__name__)

_NAME_LENGTH = 40


@dataclass
class LightingState:
    current: LightSettings
    presets: dict[str, LightSettings]
    restore: bool  # rallumer à l'ouverture de l'application
    tray_explained: bool  # l'explication de l'icône a déjà été montrée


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
        return LightingState(
            current=_settings(data.get("current")) or LightSettings("aurora", EFFECTS["aurora"].colors),
            presets=_presets(data.get("presets")),
            restore=data.get("restore") is True,
            tray_explained=data.get("tray_explained") is True,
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


def _settings(data: object) -> LightSettings | None:
    """None si une valeur manque ou ne convient pas."""
    try:
        settings = LightSettings(**{name: data[name] for name in LightSettings.__dataclass_fields__})
    except (KeyError, TypeError, ValueError):
        return None
    # Le JSON peut aussi contenir 50.5 ou true, que les bornes laissent passer.
    return settings if type(settings.speed) is type(settings.brightness) is int else None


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
