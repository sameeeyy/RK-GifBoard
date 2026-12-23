"""Thèmes animés : boucles lentes, dessinées pour un écran à 5 images par seconde au plus."""

from .aurora import Aurora
from .base import Theme
from .neon import Neon
from .particles import Particles
from .waves import Waves

THEMES: tuple[Theme, ...] = (Aurora(), Waves(), Neon(), Particles())

__all__ = ["THEMES", "Theme"]
