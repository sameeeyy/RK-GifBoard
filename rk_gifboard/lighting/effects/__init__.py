"""Animations des touches : une phase, des couleurs et une direction donnent une couleur par touche."""

from .aurora import Aurora
from .base import Effect
from .breathing import Breathing
from .fire import Fire
from .plasma import Plasma
from .rain import Rain
from .waves import Waves

EFFECTS: dict[str, Effect] = {
    effect.id: effect for effect in (Aurora(), Waves(), Rain(), Fire(), Plasma(), Breathing())
}

__all__ = ["EFFECTS", "Effect"]
